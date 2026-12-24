import assert from "node:assert/strict";
import { spawnSync } from "node:child_process";
import { mkdtempSync, mkdirSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import path from "node:path";
import test from "node:test";
import { fileURLToPath } from "node:url";

const scriptPath = fileURLToPath(
  new URL("../scripts/sync-upstream.mjs", import.meta.url),
);

function run(command, args, options = {}) {
  const result = spawnSync(command, args, {
    cwd: options.cwd,
    encoding: "utf8",
    env: options.env ?? process.env,
  });

  if (!options.allowFailure && result.status !== 0) {
    throw new Error(
      `${command} ${args.join(" ")} failed (${result.status})\n${result.stdout}\n${result.stderr}`,
    );
  }

  return result;
}

function git(cwd, ...args) {
  return run("git", args, { cwd }).stdout.trim();
}

function write(repo, relativePath, contents) {
  const target = path.join(repo, relativePath);
  mkdirSync(path.dirname(target), { recursive: true });
  writeFileSync(target, contents);
}

function configureAuthor(repo) {
  git(repo, "config", "user.name", "sync-upstream-test");
  git(repo, "config", "user.email", "sync-upstream-test@example.com");
}

function commitAll(repo, message) {
  git(repo, "add", "--all");
  git(repo, "commit", "-m", message);
  return git(repo, "rev-parse", "HEAD");
}

function initializeRepository(repo) {
  mkdirSync(repo, { recursive: true });
  git(repo, "init", "--initial-branch=main");
  configureAuthor(repo);
}

function initializeBareRepository(repo) {
  mkdirSync(repo, { recursive: true });
  git(repo, "init", "--bare", "--initial-branch=main");
}

function pushMain(worktree, bareRepository) {
  git(worktree, "remote", "add", "origin", bareRepository);
  git(worktree, "push", "-u", "origin", "main");
}

function cloneRepository(bareRepository, destination) {
  run("git", ["clone", bareRepository, destination]);
  configureAuthor(destination);
}

function createUpstream(root, { includeSecondCommit = true } = {}) {
  const worktree = path.join(root, "upstream-worktree");
  const bare = path.join(root, "upstream.git");
  initializeRepository(worktree);
  write(worktree, "app.txt", "version 1\n");
  write(worktree, "removed-after-v1.txt", "remove me\n");
  write(worktree, ".github/workflows/sync-upstream.yml", "name: upstream v1\n");
  write(worktree, ".github/workflows/ci.yml", "name: upstream ci\n");
  const firstCommit = commitAll(worktree, "upstream v1");
  initializeBareRepository(bare);
  pushMain(worktree, bare);

  let latestCommit = firstCommit;
  if (includeSecondCommit) {
    write(worktree, "app.txt", "version 2\n");
    write(worktree, "new-in-v2.txt", "new\n");
    rmSync(path.join(worktree, "removed-after-v1.txt"));
    latestCommit = commitAll(worktree, "upstream v2");
    git(worktree, "push", "origin", "main");
  }

  return { bare, firstCommit, latestCommit, worktree };
}

function createImportedDeployment(root, upstream, options = {}) {
  const worktree = path.join(root, "deployment-worktree");
  const bare = path.join(root, "deployment.git");
  initializeRepository(worktree);

  if (options.unknownBaseline) {
    write(worktree, "app.txt", "not an upstream version\n");
  } else {
    write(worktree, "app.txt", "version 1\n");
    write(worktree, "removed-after-v1.txt", "remove me\n");
  }
  const rootCommit = commitAll(worktree, "Cloudflare source repo import");

  write(
    worktree,
    ".github/workflows/sync-upstream.yml",
    "name: manually installed updater\n",
  );
  const beforeSync = commitAll(worktree, "install updater workflow");

  if (options.userChange) {
    write(worktree, "user-change.txt", "keep me\n");
    commitAll(worktree, "user customization");
  }

  initializeBareRepository(bare);
  pushMain(worktree, bare);
  git(worktree, "remote", "add", "test-upstream", upstream.bare);

  return { bare, beforeSync, rootCommit, worktree };
}

function runUpdater(worktree, upstreamBare) {
  return run(process.execPath, [scriptPath], {
    cwd: worktree,
    allowFailure: true,
    env: {
      ...process.env,
      SYNC_UPSTREAM_URL: upstreamBare,
    },
  });
}

function remoteBranch(worktree, branch) {
  return git(
    worktree,
    "ls-remote",
    "--heads",
    "origin",
    `refs/heads/${branch}`,
  ).split("\t")[0];
}

function withTemporaryRepository(testFunction) {
  const root = mkdtempSync(path.join(tmpdir(), "upstream-sync-test-"));
  try {
    testFunction(root);
  } finally {
    rmSync(root, { recursive: true, force: true });
  }
}

test("is a no-op when already up to date and creates no backup branch", () => {
  withTemporaryRepository((root) => {
    const upstream = createUpstream(root);
    const originBare = path.join(root, "deployment.git");
    initializeBareRepository(originBare);
    git(upstream.worktree, "remote", "add", "deployment", originBare);
    git(upstream.worktree, "push", "deployment", "main");

    const runner = path.join(root, "runner");
    cloneRepository(originBare, runner);
    const before = git(runner, "rev-parse", "HEAD");
    const result = runUpdater(runner, upstream.bare);

    assert.equal(result.status, 0, result.stderr);
    assert.equal(git(runner, "rev-parse", "HEAD"), before);
    assert.equal(remoteBranch(runner, "backup-before-first-upstream-sync"), "");
    assert.match(result.stdout, /already up to date/);
  });
});

test("creates one single-parent three-way sync commit when behind a shared ancestor", () => {
  withTemporaryRepository((root) => {
    const upstream = createUpstream(root, { includeSecondCommit: false });
    const originBare = path.join(root, "deployment.git");
    initializeBareRepository(originBare);
    git(upstream.worktree, "remote", "add", "deployment", originBare);
    git(upstream.worktree, "push", "deployment", "main");

    write(upstream.worktree, "app.txt", "version 2\n");
    upstream.latestCommit = commitAll(upstream.worktree, "upstream v2");
    git(upstream.worktree, "push", "origin", "main");

    const runner = path.join(root, "runner");
    cloneRepository(originBare, runner);
    write(
      runner,
      ".github/workflows/sync-upstream.yml",
      "name: deployment updater\n",
    );
    commitAll(runner, "keep deployment updater");
    git(runner, "push", "origin", "main");
    const result = runUpdater(runner, upstream.bare);

    assert.equal(result.status, 0, result.stderr);
    assert.equal(
      git(runner, "show", "HEAD:.github/workflows/sync-upstream.yml"),
      "name: deployment updater",
    );
    assert.equal(
      git(
        runner,
        "diff",
        "--name-only",
        "HEAD",
        "upstream/main",
        "--",
        ".",
        ":(exclude).github/workflows/**",
      ),
      "",
    );
    assert.equal(
      git(runner, "rev-list", "--parents", "-n", "1", "HEAD").split(" ").length,
      2,
    );
    assert.match(
      git(runner, "show", "-s", "--format=%B", "HEAD"),
      new RegExp(`Upstream-Commit: ${upstream.latestCommit}`),
    );
    assert.equal(remoteBranch(runner, "backup-before-first-upstream-sync"), "");
    assert.match(result.stdout, /as the three-way merge base/);
  });
});

test("first sync without shared history verifies the import, backs up, and syncs the full tree", () => {
  withTemporaryRepository((root) => {
    const upstream = createUpstream(root);
    const deployment = createImportedDeployment(root, upstream);
    const result = runUpdater(deployment.worktree, upstream.bare);

    assert.equal(result.status, 0, result.stderr);
    assert.equal(
      remoteBranch(deployment.worktree, "backup-before-first-upstream-sync"),
      deployment.beforeSync,
    );
    assert.equal(
      git(
        deployment.worktree,
        "diff",
        "--name-only",
        "HEAD",
        "upstream/main",
        "--",
        ".",
        ":(exclude).github/workflows/**",
      ),
      "",
    );
    assert.equal(
      git(
        deployment.worktree,
        "show",
        "HEAD:.github/workflows/sync-upstream.yml",
      ),
      "name: manually installed updater",
    );
    assert.equal(
      git(deployment.worktree, "ls-files", ".github/workflows/ci.yml"),
      "",
    );
    assert.equal(
      git(
        deployment.worktree,
        "rev-list",
        "--parents",
        "-n",
        "1",
        "HEAD",
      ).split(" ").length,
      2,
    );
    assert.match(
      git(deployment.worktree, "show", "-s", "--format=%B", "HEAD"),
      new RegExp(`Upstream-Commit: ${upstream.latestCommit}`),
    );
    assert.notEqual(
      run(
        "git",
        ["merge-base", "--is-ancestor", upstream.latestCommit, "HEAD"],
        { cwd: deployment.worktree, allowFailure: true },
      ).status,
      0,
    );
    assert.equal(
      git(deployment.worktree, "ls-files", "removed-after-v1.txt"),
      "",
    );
  });
});

test("first sync already at latest still records the baseline with an empty commit", () => {
  withTemporaryRepository((root) => {
    const upstream = createUpstream(root, { includeSecondCommit: false });
    const deployment = createImportedDeployment(root, upstream);
    const before = git(deployment.worktree, "rev-parse", "HEAD");
    const beforeTree = git(deployment.worktree, "rev-parse", "HEAD^{tree}");

    const result = runUpdater(deployment.worktree, upstream.bare);
    const after = git(deployment.worktree, "rev-parse", "HEAD");

    assert.equal(result.status, 0, result.stderr);
    assert.notEqual(after, before);
    assert.equal(
      git(deployment.worktree, "rev-parse", "HEAD^{tree}"),
      beforeTree,
    );
    assert.deepEqual(
      git(
        deployment.worktree,
        "rev-list",
        "--parents",
        "-n",
        "1",
        "HEAD",
      ).split(" "),
      [after, before],
    );
    assert.match(
      git(deployment.worktree, "show", "-s", "--format=%B", "HEAD"),
      new RegExp(`Upstream-Commit: ${upstream.latestCommit}`),
    );
  });
});

test("first sync refuses user changes outside workflows and does not push", () => {
  withTemporaryRepository((root) => {
    const upstream = createUpstream(root);
    const deployment = createImportedDeployment(root, upstream, {
      userChange: true,
    });
    const before = remoteBranch(deployment.worktree, "main");
    const result = runUpdater(deployment.worktree, upstream.bare);

    assert.notEqual(result.status, 0);
    assert.match(result.stderr, /files outside \.github\/workflows changed since import/);
    assert.match(result.stderr, /user-change\.txt/);
    assert.equal(remoteBranch(deployment.worktree, "main"), before);
    assert.equal(
      remoteBranch(deployment.worktree, "backup-before-first-upstream-sync"),
      "",
    );
  });
});

test("first sync refuses when no upstream version matches the import", () => {
  withTemporaryRepository((root) => {
    const upstream = createUpstream(root);
    const deployment = createImportedDeployment(root, upstream, {
      unknownBaseline: true,
    });
    const before = remoteBranch(deployment.worktree, "main");
    const result = runUpdater(deployment.worktree, upstream.bare);

    assert.notEqual(result.status, 0);
    assert.match(result.stderr, /match no upstream version/);
    assert.equal(remoteBranch(deployment.worktree, "main"), before);
    assert.equal(
      remoteBranch(deployment.worktree, "backup-before-first-upstream-sync"),
      "",
    );
  });
});

test("never overwrites an existing backup branch", () => {
  withTemporaryRepository((root) => {
    const upstream = createUpstream(root);
    const deployment = createImportedDeployment(root, upstream);
    git(
      deployment.worktree,
      "push",
      "origin",
      `${deployment.rootCommit}:refs/heads/backup-before-first-upstream-sync`,
    );

    const result = runUpdater(deployment.worktree, upstream.bare);

    assert.equal(result.status, 0, result.stderr);
    assert.equal(
      remoteBranch(deployment.worktree, "backup-before-first-upstream-sync"),
      deployment.rootCommit,
    );
    assert.match(result.stdout, /already exists; keeping it untouched/);
  });
});

test("re-running after a successful first sync is idempotent", () => {
  withTemporaryRepository((root) => {
    const upstream = createUpstream(root);
    const deployment = createImportedDeployment(root, upstream);
    const firstResult = runUpdater(deployment.worktree, upstream.bare);
    assert.equal(firstResult.status, 0, firstResult.stderr);
    const afterFirstSync = git(deployment.worktree, "rev-parse", "HEAD");

    const secondResult = runUpdater(deployment.worktree, upstream.bare);

    assert.equal(secondResult.status, 0, secondResult.stderr);
    assert.equal(git(deployment.worktree, "rev-parse", "HEAD"), afterFirstSync);
    assert.equal(remoteBranch(deployment.worktree, "main"), afterFirstSync);
    assert.match(secondResult.stdout, /merge base from recorded sync/);
    assert.match(secondResult.stdout, /already up to date/);
  });
});

test("a code conflict leaves the working tree alone and pushes nothing", () => {
  withTemporaryRepository((root) => {
    const upstream = createUpstream(root, { includeSecondCommit: false });
    const originBare = path.join(root, "deployment.git");
    initializeBareRepository(originBare);
    git(upstream.worktree, "remote", "add", "deployment", originBare);
    git(upstream.worktree, "push", "deployment", "main");

    const runner = path.join(root, "runner");
    cloneRepository(originBare, runner);
    write(runner, "app.txt", "deployment change\n");
    const deploymentCommit = commitAll(runner, "deployment change");
    git(runner, "push", "origin", "main");

    write(upstream.worktree, "app.txt", "upstream change\n");
    commitAll(upstream.worktree, "upstream change");
    git(upstream.worktree, "push", "origin", "main");

    const result = runUpdater(runner, upstream.bare);

    assert.notEqual(result.status, 0);
    assert.match(result.stderr, /CONFLICT|conflicts with this repository/);
    assert.equal(remoteBranch(runner, "main"), deploymentCommit);
    assert.equal(git(runner, "rev-parse", "HEAD"), deploymentCommit);
    assert.equal(git(runner, "status", "--porcelain"), "");
  });
});

test("keeps non-conflicting user changes after a prior sync without adding an upstream parent", () => {
  withTemporaryRepository((root) => {
    const upstream = createUpstream(root);
    const deployment = createImportedDeployment(root, upstream);
    const firstResult = runUpdater(deployment.worktree, upstream.bare);
    assert.equal(firstResult.status, 0, firstResult.stderr);

    write(deployment.worktree, "user-note.txt", "deployment note\n");
    const userCommit = commitAll(deployment.worktree, "user note");
    git(deployment.worktree, "push", "origin", "main");

    write(upstream.worktree, "upstream-v3.txt", "upstream v3\n");
    const upstreamV3 = commitAll(upstream.worktree, "upstream v3");
    git(upstream.worktree, "push", "origin", "main");

    const result = runUpdater(deployment.worktree, upstream.bare);

    assert.equal(result.status, 0, result.stderr);
    assert.equal(
      git(deployment.worktree, "show", "HEAD:user-note.txt"),
      "deployment note",
    );
    assert.equal(
      git(deployment.worktree, "show", "HEAD:upstream-v3.txt"),
      "upstream v3",
    );
    assert.deepEqual(
      git(
        deployment.worktree,
        "rev-list",
        "--parents",
        "-n",
        "1",
        "HEAD",
      ).split(" "),
      [git(deployment.worktree, "rev-parse", "HEAD"), userCommit],
    );
    assert.notEqual(
      run("git", ["merge-base", "--is-ancestor", upstreamV3, "HEAD"], {
        cwd: deployment.worktree,
        allowFailure: true,
      }).status,
      0,
    );
    assert.match(
      git(deployment.worktree, "show", "-s", "--format=%B", "HEAD"),
      new RegExp(`Upstream-Commit: ${upstreamV3}`),
    );
  });
});

test("upstream workflow-only changes update the baseline with an empty commit", () => {
  withTemporaryRepository((root) => {
    const upstream = createUpstream(root);
    const deployment = createImportedDeployment(root, upstream);
    const firstResult = runUpdater(deployment.worktree, upstream.bare);
    assert.equal(firstResult.status, 0, firstResult.stderr);
    const before = git(deployment.worktree, "rev-parse", "HEAD");
    const beforeTree = git(deployment.worktree, "rev-parse", "HEAD^{tree}");

    write(
      upstream.worktree,
      ".github/workflows/ci.yml",
      "name: upstream ci v2\n",
    );
    const workflowOnlyCommit = commitAll(upstream.worktree, "update workflow");
    git(upstream.worktree, "push", "origin", "main");

    const result = runUpdater(deployment.worktree, upstream.bare);
    const after = git(deployment.worktree, "rev-parse", "HEAD");

    assert.equal(result.status, 0, result.stderr);
    assert.notEqual(after, before);
    assert.equal(
      git(deployment.worktree, "rev-parse", "HEAD^{tree}"),
      beforeTree,
    );
    assert.deepEqual(
      git(
        deployment.worktree,
        "rev-list",
        "--parents",
        "-n",
        "1",
        "HEAD",
      ).split(" "),
      [after, before],
    );
    assert.match(
      git(deployment.worktree, "show", "-s", "--format=%B", "HEAD"),
      new RegExp(`Upstream-Commit: ${workflowOnlyCommit}`),
    );
    assert.match(result.stdout, /keeping this repository's workflows/);
  });
});

test("syncs when neither side has .github/workflows", () => {
  withTemporaryRepository((root) => {
    const upstreamWorktree = path.join(root, "upstream-worktree");
    const upstreamBare = path.join(root, "upstream.git");
    initializeRepository(upstreamWorktree);
    write(upstreamWorktree, "app.txt", "version 1\n");
    commitAll(upstreamWorktree, "v1");
    initializeBareRepository(upstreamBare);
    pushMain(upstreamWorktree, upstreamBare);

    const originBare = path.join(root, "deployment.git");
    initializeBareRepository(originBare);
    git(upstreamWorktree, "remote", "add", "deployment", originBare);
    git(upstreamWorktree, "push", "deployment", "main");
    write(upstreamWorktree, "app.txt", "version 2\n");
    commitAll(upstreamWorktree, "v2");
    git(upstreamWorktree, "push", "origin", "main");

    const runner = path.join(root, "runner");
    cloneRepository(originBare, runner);
    const result = runUpdater(runner, upstreamBare);

    assert.equal(result.status, 0, result.stderr);
    assert.equal(git(runner, "show", "HEAD:app.txt"), "version 2");
    assert.equal(git(runner, "status", "--porcelain"), "");
  });
});

test("prefers a newer merge-base over a stale trailer so upstream reverts apply", () => {
  withTemporaryRepository((root) => {
    const upstream = createUpstream(root, { includeSecondCommit: false });
    const originBare = path.join(root, "deployment.git");
    initializeBareRepository(originBare);
    git(upstream.worktree, "remote", "add", "deployment", originBare);
    git(upstream.worktree, "push", "deployment", "main");

    write(upstream.worktree, "app.txt", "version 2\n");
    commitAll(upstream.worktree, "upstream v2");
    git(upstream.worktree, "push", "origin", "main");
    const runner = path.join(root, "runner");
    cloneRepository(originBare, runner);
    assert.equal(runUpdater(runner, upstream.bare).status, 0); // records trailer = v2

    write(upstream.worktree, "risky.txt", "added in v3\n");
    commitAll(upstream.worktree, "upstream v3 adds risky");
    git(upstream.worktree, "push", "origin", "main");
    git(runner, "fetch", "upstream");
    git(runner, "merge", "--no-edit", "upstream/main"); // deployer merges by hand
    git(runner, "push", "origin", "main");

    git(upstream.worktree, "rm", "-q", "risky.txt");
    commitAll(upstream.worktree, "upstream v4 reverts risky");
    git(upstream.worktree, "push", "origin", "main");
    const result = runUpdater(runner, upstream.bare);

    assert.equal(result.status, 0, result.stderr);
    assert.equal(git(runner, "ls-files", "risky.txt"), "");
  });
});
