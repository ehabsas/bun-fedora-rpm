# Bun relinking bundle

This bundle contains the Bun source tree, the pinned WebKit checkout, the generated build graph, C/C++ object files, Rust archives, response files, and the exact link/strip commands captured from the upstream Bun 1.5 build system.

## Contents and purpose

- `build/release-local/obj/`: C/C++ objects, including JavaScriptCore/WebKit and Bun's JavaScriptCore bindings.
- `build/release-local/rust-target/`: Rust `.rlib` archives consumed by the final link.
- `build/release-local/bun-profile.rsp` and, when present, `bun-profile.lazy.rsp`: exact link inputs.
- `build/release-local/relink-command.sh`: exact linker and strip commands, with source/build paths made relocatable.
- `build/release-local/compile_commands.json`: compiler arguments for source objects.
- `vendor/WebKit/` and the rest of the source tree: source and license notices for rebuilding or modifying linked components.

## Relinking

Install the same build toolchain used by Bun 1.5. The upstream requirements for Fedora include LLVM/Clang 23.1.1, CMake, Go, Perl, ICU development files, static libatomic/libstdc++, and the pinned Rust nightly with `rust-src`.

Extract the archive into a writable directory, then:

1. Edit the required source under `vendor/WebKit/` (do not run `bun sync-webkit-source` afterward, because that resets the checkout to the upstream pin).
2. Rebuild the changed object files using the matching entries in `build/release-local/compile_commands.json`. Keep the object output paths unchanged.
3. Run `build/release-local/relink-command.sh` from the extracted source tree. It reuses the supplied response files and relinks the application, then creates the stripped `build/release-local/bun`.

The generated manifest records the original build root and toolchain. The response files are relative to `build/release-local`; the link script relocates the source/build root while preserving those relative object paths.

For a full source rebuild instead of an object-only relink, put `build/release-local` on `PATH` and run `bun run build:release:local` from the source root.

This bundle is provided to support the LGPL relinking requirement. It is **not marked verified** until an independent test modifies JavaScriptCore, rebuilds the affected objects, successfully relinks Bun, and passes runtime checks on both x86_64 and aarch64.
