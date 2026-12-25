#!/usr/bin/env node
import { Command } from "commander";
import { text, isCancel } from "@clack/prompts";
import { readFileSync, writeFileSync } from "node:fs";

const program = new Command("tripnote");
program.command("new").action(async () => {
  const name = await text({ message: "Trip name" });
  if (isCancel(name)) process.exit(1);
  writeFileSync("trip.json", JSON.stringify({ name, stops: [] }));
});
program.command("show").action(() => {
  console.log(JSON.parse(readFileSync("trip.json", "utf8")));
});
program.parse();
