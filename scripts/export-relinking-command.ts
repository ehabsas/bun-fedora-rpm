import { chmodSync, existsSync, writeFileSync } from "node:fs";
import { basename, join, relative, sep } from "node:path";
import { configOf, configure } from "./build/configure.ts";
import { quote } from "./build/shell.ts";

const input = {
  profile: "release-local",
  overrides: { buildDir: "build/release-local", packageManager: "npm" },
};
const { cfg, toolchain } = configOf(input);
const { graph } = configure(cfg, toolchain);

const linkEdges = graph.edges.filter(
  edge => (edge.rule === "link" || edge.rule === "link_trimmable") && basename(edge.outputs[0] ?? "") === "bun-profile",
);
if (linkEdges.length !== 1) {
  throw new Error(`Expected one bun-profile link edge; found ${linkEdges.length}`);
}
const stripEdges = graph.edges.filter(
  edge => edge.rule === "strip" && basename(edge.outputs[0] ?? "") === "bun",
);
if (stripEdges.length !== 1) {
  throw new Error(`Expected one stripped bun output edge; found ${stripEdges.length}`);
}

const linkEdge = linkEdges[0]!;
const stripEdge = stripEdges[0]!;
const response = graph.responseFile(linkEdge);
if (response === undefined) throw new Error("Bun link edge has no response file");

// Keep build-tree inputs relative, but preserve absolute paths for system
// libraries outside the build tree so the response file remains relocatable.
const responseContent =
  linkEdge.inputs
    .map(path => {
      const inputPath = path.startsWith(cfg.buildDir + sep) ? relative(cfg.buildDir, path) : path;
      return quote(inputPath, true);
    })
    .join("\n") + "\n";
writeFileSync(response.path, responseContent);

const lazyResponsePath = `${linkEdge.outputs[0]}.lazy.rsp`;
const lazyResponse = graph.files.get(lazyResponsePath);
const hasLazyResponse = typeof lazyResponse === "string" && lazyResponse.length > 0;
if (hasLazyResponse) writeFileSync(lazyResponsePath, lazyResponse);

const relocate = (command: string) =>
  command.replaceAll(cfg.buildDir, "$BUILD_DIR").replaceAll(cfg.cwd, "$ROOT");
const commands = [relocate(graph.commandLine(linkEdge))];
if (hasLazyResponse && !commands[0]!.includes("bun-profile.lazy.rsp")) {
  throw new Error("The link command does not reference the generated lazy response file");
}
commands.push(relocate(graph.commandLine(stripEdge)));

const buildDir = cfg.buildDir;
const root = cfg.cwd;
const scriptPath = join(buildDir, "relink-command.sh");
const script = [
  "#!/usr/bin/env bash",
  "set -Eeuo pipefail",
  'ROOT="$(cd -- "$(dirname -- "${BASH_SOURCE[0]}")/../.." && pwd)"',
  'BUILD_DIR="${ROOT}/build/release-local"',
  'cd "${BUILD_DIR}"',
  ...commands,
  '"${BUILD_DIR}/bun" --version',
  "",
].join("\n");
writeFileSync(scriptPath, script);
chmodSync(scriptPath, 0o755);

const manifest = {
  profile: "release-local",
  packageManager: "npm",
  nodeVersion: process.versions.node,
  sourceRoot: root,
  buildDir,
  linkedExecutable: basename(linkEdge.outputs[0]!),
  strippedExecutable: basename(stripEdge.outputs[0]!),
  linkResponseFile: basename(response.path),
  lazyResponseFile: hasLazyResponse ? basename(lazyResponsePath) : null,
  linkInputs: linkEdge.inputs.map(path => graph.rel(path)),
  lazyInputs: hasLazyResponse ? (lazyResponse.match(/\S+/g) ?? []).length : 0,
  linker: cfg.cxx,
  strip: cfg.strip,
  llvmVersion: cfg.clangVersion,
  rustCompiler: cfg.rustc,
  note: "Generated from Bun's configured Node/npm release-local build graph. Keep this manifest and response files together with obj/ and rust-target/.",
};
writeFileSync(join(buildDir, "relinking-manifest.json"), JSON.stringify(manifest, null, 2) + "\n");

if (!existsSync(scriptPath)) throw new Error("Failed to write relink-command.sh");
console.log(`Exported exact link and strip commands to ${scriptPath}`);
