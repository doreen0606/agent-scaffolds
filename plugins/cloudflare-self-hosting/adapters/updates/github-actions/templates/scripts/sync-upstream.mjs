// Safely pull upstream updates into a repo created by "Deploy to Cloudflare".
// Adapted from taiwan-fin-hub (MIT). Run by .github/workflows/sync-upstream.yml.
//
// Guarantees:
// - Never force-pushes. Every sync is ONE new single-parent commit on top of the deployer's main.
// - Three-way merge (git merge-tree) against the last synced upstream commit, recorded in a
//   commit trailer, so the deployer's own edits survive and real conflicts stop the sync.
// - The deployer's .github/workflows are preserved (upstream workflows are never imported:
//   a workflow is code that runs with the repo's token).
// - First sync of an imported repo (no shared history) proceeds only if the initial tree
//   matches some upstream commit and nothing outside workflows changed; a backup branch is
//   pushed first and never overwritten.
//
// Config: set UPSTREAM_URL below (or env SYNC_UPSTREAM_URL). Optional env: SYNC_UPSTREAM_BRANCH,
// SYNC_TARGET_BRANCH, SYNC_ORIGIN_REMOTE, SYNC_BACKUP_BRANCH.

import { createHash } from "node:crypto";
import { spawnSync } from "node:child_process";
import { mkdtempSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";
import { fileURLToPath } from "node:url";

const UPSTREAM_URL = "https://github.com/{{scaffold.upstream_repo}}.git";
const UPSTREAM_TRAILER = "Upstream-Commit";
const WORKFLOW_PREFIX = ".github/workflows/";
const WORKFLOW_PATHSPEC = ".github/workflows";
const BOT_NAME = "upstream-sync-bot";
const BOT_EMAIL = "41898282+github-actions[bot]@users.noreply.github.com";
const GIT_MAX_BUFFER = 64 * 1024 * 1024; // ls-tree of a large monorepo exceeds the 1 MiB default

class SyncError extends Error {}

function runGit(args, { allowedExitCodes = [0], environment = {}, output = "text" } = {}) {
  const result = spawnSync("git", args, {
    cwd: process.cwd(),
    encoding: output === "buffer" ? undefined : "utf8",
    env: { ...process.env, ...environment },
    maxBuffer: GIT_MAX_BUFFER,
  });
  if (result.error) throw new SyncError(`cannot run git ${args.join(" ")}: ${result.error.message}`);
  if (!allowedExitCodes.includes(result.status)) {
    const details = [result.stdout?.toString().trim(), result.stderr?.toString().trim()]
      .filter(Boolean)
      .join("\n");
    throw new SyncError(`git ${args.join(" ")} failed (exit ${result.status})${details ? `:\n${details}` : ""}`);
  }
  return result;
}

const gitText = (args, options) => runGit(args, options).stdout.trim();

function nulList(buffer) {
  return buffer.length === 0 ? [] : buffer.subarray(0, -1).toString("utf8").split("\0");
}

function assertCleanWorkingTree() {
  if (gitText(["status", "--porcelain", "--untracked-files=all"])) {
    throw new SyncError("working tree has uncommitted changes; stopping so nothing is overwritten.");
  }
}

function treeFingerprint(commit) {
  const entries = nulList(runGit(["ls-tree", "-r", "-z", "--full-tree", commit], { output: "buffer" }).stdout);
  const hash = createHash("sha256");
  for (const entry of entries) {
    const filePath = entry.slice(entry.indexOf("\t") + 1);
    if (!filePath.startsWith(WORKFLOW_PREFIX)) hash.update(`${entry}\0`);
  }
  return hash.digest("hex");
}

function findMatchingUpstreamCommit(rootCommit, upstreamRef) {
  const expected = treeFingerprint(rootCommit);
  return gitText(["rev-list", upstreamRef])
    .split("\n")
    .filter(Boolean)
    .find((commit) => treeFingerprint(commit) === expected);
}

function changedPathsOutsideWorkflows(rootCommit) {
  const output = runGit(["diff", "--no-renames", "--name-only", "-z", rootCommit, "HEAD"], { output: "buffer" }).stdout;
  return nulList(output).filter((p) => p && !p.startsWith(WORKFLOW_PREFIX));
}

function mergeBase(left, right) {
  const result = runGit(["merge-base", left, right], { allowedExitCodes: [0, 1] });
  return result.status === 0 ? result.stdout.trim() : undefined;
}

function isAncestor(ancestor, descendant) {
  return runGit(["merge-base", "--is-ancestor", ancestor, descendant], { allowedExitCodes: [0, 1] }).status === 0;
}

function ensureBackupBranch(originRemote, backupBranch) {
  const ref = `refs/heads/${backupBranch}`;
  const result = runGit(["ls-remote", "--exit-code", "--heads", originRemote, ref], { allowedExitCodes: [0, 2] });
  if (result.status === 0) {
    console.log(`backup branch ${backupBranch} already exists; keeping it untouched.`);
    return;
  }
  console.log(`creating first-sync backup branch: ${backupBranch}`);
  runGit(["push", originRemote, `HEAD:${ref}`]);
}

function findRecordedUpstreamCommit(upstreamRef) {
  const candidates = gitText(["log", "--format=%H", "--grep", `${UPSTREAM_TRAILER}:`, "HEAD"])
    .split("\n")
    .filter(Boolean);
  for (const candidate of candidates) {
    const message = gitText(["show", "-s", "--format=%B", candidate]);
    const recorded = [...message.matchAll(new RegExp(`^${UPSTREAM_TRAILER}: ([0-9a-f]{40,64})$`, "gm"))].at(-1)?.[1];
    if (!recorded) continue;
    const exists = runGit(["cat-file", "-e", `${recorded}^{commit}`], { allowedExitCodes: [0, 128] }).status === 0;
    if (!exists || !isAncestor(recorded, upstreamRef)) {
      throw new SyncError(`recorded upstream commit ${recorded} is no longer in upstream history; cannot pick a safe merge base.`);
    }
    return recorded;
  }
  return undefined;
}

function treeEntries(commit, pathspec) {
  const output = runGit(["ls-tree", "-r", "-z", "--full-tree", commit, "--", pathspec], { output: "buffer" }).stdout;
  return nulList(output).map((entry) => {
    const match = /^(\d+) \w+ ([0-9a-f]+)\t(.+)$/.exec(entry);
    if (!match) throw new SyncError(`cannot parse git tree entry: ${entry}`);
    return { mode: match[1], object: match[2], path: match[3] };
  });
}

function treeWithWorkflowsFrom(sourceCommit, workflowSourceCommit) {
  const directory = mkdtempSync(path.join(tmpdir(), "upstream-sync-index-"));
  const environment = { GIT_INDEX_FILE: path.join(directory, "index") };
  try {
    runGit(["read-tree", sourceCommit], { environment });
    for (const entry of treeEntries(sourceCommit, WORKFLOW_PATHSPEC)) {
      runGit(["update-index", "--force-remove", "--", entry.path], { environment });
    }
    for (const entry of treeEntries(workflowSourceCommit, WORKFLOW_PATHSPEC)) {
      runGit(["update-index", "--add", "--cacheinfo", entry.mode, entry.object, entry.path], { environment });
    }
    return gitText(["write-tree"], { environment });
  } finally {
    rmSync(directory, { recursive: true, force: true });
  }
}

function temporaryCommitForTree(tree) {
  return gitText(["commit-tree", tree, "-m", "temporary sync merge tree"], {
    environment: {
      GIT_AUTHOR_NAME: BOT_NAME,
      GIT_AUTHOR_EMAIL: BOT_EMAIL,
      GIT_COMMITTER_NAME: BOT_NAME,
      GIT_COMMITTER_EMAIL: BOT_EMAIL,
    },
  });
}

function mergeTree(base, ours, theirs) {
  const result = runGit(["merge-tree", "--write-tree", `--merge-base=${base}`, ours, theirs], { allowedExitCodes: [0, 1] });
  const tree = result.stdout.split("\n", 1)[0].trim();
  if (!/^[0-9a-f]{40,64}$/.test(tree)) throw new SyncError(`git merge-tree returned no tree:\n${result.stdout.trim()}`);
  return { conflict: result.status === 1, output: result.stdout.trim(), tree };
}

function buildMergedTree(base, upstreamRef) {
  const direct = mergeTree(base, "HEAD", upstreamRef);
  if (!direct.conflict) return direct.tree;
  // Retry with every side's workflows masked to HEAD's: workflow-only conflicts are resolved
  // in the deployer's favour; any code conflict still stops the sync.
  const maskedBase = temporaryCommitForTree(treeWithWorkflowsFrom(base, "HEAD"));
  const maskedUpstream = temporaryCommitForTree(treeWithWorkflowsFrom(upstreamRef, "HEAD"));
  const masked = mergeTree(maskedBase, "HEAD", maskedUpstream);
  if (masked.conflict) {
    throw new SyncError(`upstream code conflicts with this repository; nothing was pushed:\n${masked.output}`);
  }
  console.log("differences only in .github/workflows; keeping this repository's workflows.");
  return masked.tree;
}

function createSyncCommit(mergedTree, upstreamCommit, previousHead) {
  runGit(["read-tree", "--reset", "-u", mergedTree]);
  // `git restore` errors when the pathspec matches nothing on either side; skip in that case.
  if (treeEntries(previousHead, WORKFLOW_PATHSPEC).length || treeEntries(mergedTree, WORKFLOW_PATHSPEC).length) {
    runGit(["restore", "--source", previousHead, "--staged", "--worktree", "--", WORKFLOW_PATHSPEC]);
  }
  runGit([
    "commit", "--allow-empty",
    "-m", `chore: sync upstream ${upstreamCommit.slice(0, 12)}`,
    "-m", `${UPSTREAM_TRAILER}: ${upstreamCommit}`,
  ]);
  const workflowsKept = runGit(["diff", "--quiet", previousHead, "HEAD", "--", WORKFLOW_PATHSPEC], { allowedExitCodes: [0, 1] });
  if (workflowsKept.status !== 0) throw new SyncError("sync would change this repository's workflows; not pushing.");
  const [, ...parents] = gitText(["rev-list", "--parents", "-n", "1", "HEAD"]).split(" ");
  if (parents.length !== 1 || parents[0] !== previousHead) {
    throw new SyncError("sync commit is not a single-parent child of the previous HEAD; not pushing.");
  }
}

function establishFirstSyncBaseline(upstreamRef, originRemote, backupBranch) {
  console.log("no shared history (repository was imported); running first-sync safety checks.");
  const roots = gitText(["rev-list", "--max-parents=0", "HEAD"]).split("\n").filter(Boolean);
  if (roots.length !== 1) throw new SyncError(`branch has ${roots.length} root commits; cannot identify the imported version.`);
  const match = findMatchingUpstreamCommit(roots[0], upstreamRef);
  if (!match) {
    throw new SyncError("the imported files match no upstream version (ignoring .github/workflows); stopping so nothing is overwritten.");
  }
  const changed = changedPathsOutsideWorkflows(roots[0]);
  if (changed.length > 0) {
    const preview = changed.slice(0, 10).map((p) => `- ${p}`);
    if (changed.length > 10) preview.push(`- and ${changed.length - 10} more`);
    throw new SyncError(`files outside .github/workflows changed since import; merge upstream manually:\n${preview.join("\n")}`);
  }
  console.log(`imported files match upstream commit ${match}; checks passed.`);
  ensureBackupBranch(originRemote, backupBranch);
  return match;
}

function resolveUpstreamUrl() {
  const url = process.env.SYNC_UPSTREAM_URL?.trim() || UPSTREAM_URL;
  if (url.includes("{{scaffold.") || url.endsWith("/OWNER/REPO.git")) throw new SyncError("the upstream repository is not set: re-run the generator with --set upstream_repo=OWNER/NAME (or set SYNC_UPSTREAM_URL).");
  return url;
}

export function syncUpstream() {
  const upstreamUrl = resolveUpstreamUrl();
  const upstreamBranch = process.env.SYNC_UPSTREAM_BRANCH?.trim() || "main";
  const targetBranch = process.env.SYNC_TARGET_BRANCH?.trim() || "main";
  const originRemote = process.env.SYNC_ORIGIN_REMOTE?.trim() || "origin";
  const backupBranch = process.env.SYNC_BACKUP_BRANCH?.trim() || "backup-before-first-upstream-sync";
  const upstreamRef = `upstream/${upstreamBranch}`;

  assertCleanWorkingTree();
  const hasRemote = runGit(["remote", "get-url", "upstream"], { allowedExitCodes: [0, 2] }).status === 0;
  runGit(["remote", hasRemote ? "set-url" : "add", "upstream", upstreamUrl]);
  console.log(`fetching ${upstreamBranch} from ${upstreamUrl} ...`);
  runGit(["fetch", "--no-tags", "upstream", `+refs/heads/${upstreamBranch}:refs/remotes/${upstreamRef}`]);

  const before = gitText(["rev-parse", "HEAD"]);
  const upstreamCommit = gitText(["rev-parse", upstreamRef]);
  const recorded = findRecordedUpstreamCommit(upstreamRef);
  const sharedBase = mergeBase("HEAD", upstreamRef);
  // A manual `git merge upstream/main` after the last sync makes the shared merge-base newer
  // than the trailer; the newer one is the correct base (a stale base can resurrect reverted code).
  let base = recorded && sharedBase && sharedBase !== recorded && isAncestor(recorded, sharedBase) ? sharedBase : recorded;
  if (base) console.log(`merge base from recorded sync: ${base}`);
  base ??= sharedBase;
  let firstSync = false;
  if (!base) {
    base = establishFirstSyncBaseline(upstreamRef, originRemote, backupBranch);
    firstSync = true;
  }
  console.log(`using ${base} as the three-way merge base.`);

  if (base === upstreamCommit && !firstSync) {
    console.log("already up to date; nothing to do.");
    return;
  }
  createSyncCommit(buildMergedTree(base, upstreamRef), upstreamCommit, before);
  console.log(`pushing to ${originRemote}/${targetBranch} ...`);
  runGit(["push", originRemote, `HEAD:refs/heads/${targetBranch}`]);
  console.log("sync complete; Workers Builds will redeploy from the new commit.");
}

if (process.argv[1] && path.resolve(process.argv[1]) === fileURLToPath(import.meta.url)) {
  try {
    syncUpstream();
  } catch (error) {
    console.error(`sync failed: ${error instanceof Error ? error.message : error}`);
    process.exitCode = 1;
  }
}
