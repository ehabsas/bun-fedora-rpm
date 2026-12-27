# Bun relinking bundle

This bundle contains the Bun source tree, the pinned WebKit checkout, the generated build graph, C/C++ object files, Rust archives, response files, and the exact link/strip commands captured from the upstream Bun 1.5 build system.

## Contents and purpose

- `build/release-local/obj/`: C/C++ objects, including JavaScriptCore/WebKit and Bun's JavaScriptCore bindings.
- `build/release-local/rust-target/`: Rust `.rlib` archives consumed by the final link.
- `build/release-local/bun-profile.rsp` and, when present, `bun-profile.lazy.rsp`: exact link inputs.
- `build/release-local/relink-command.sh`: exact linker and strip commands, with source/build paths made relocatable.
- `build/release-local/compile_commands.json`: compiler arguments for source objects.
- `build/release-local/relinking-manifest.json`: pinned WebKit commit, toolchain identity, and original build paths.
- `vendor/WebKit/` and the rest of the source tree: source and license notices for rebuilding or modifying linked components.

## Relinking

Install the same native build toolchain used for the RPM. Fedora 44 uses the upstream-pinned LLVM/Clang 23.1.1 toolchain and a private ICU 70 compatibility library; Fedora 45 uses its system LLVM/Clang 23.x toolchain. The manifest records the exact compiler version and WebKit revision used for the package. Also install CMake, Go, Perl, ICU development files, static libatomic/libstdc++, and the pinned Rust nightly with `rust-src`.

Extract the archive into a writable directory, then:

1. Edit the required source under `vendor/WebKit/` (do not run `git checkout` or `bun sync-webkit-source` afterward, because that resets the checkout to the upstream pin).
2. Rebuild each changed object using its matching entry in `build/release-local/compile_commands.json`. The compile database records the original build root; replace that prefix with the extracted source root and replace the original build directory with the extracted `build/release-local` directory. Keep the object output paths unchanged. The included `scripts/test-relinking-build.py` demonstrates this path remapping and compilation process.
3. Run `build/release-local/relink-command.sh` from the extracted source tree. It reuses the supplied response files and relinks the application, then creates the stripped `build/release-local/bun`.

The response files use paths relative to `build/release-local` for bundled objects and absolute paths for system libraries. The relink script adjusts the build root while preserving the object paths.

For a full source rebuild instead of an object-only relink, restore the JavaScript build dependencies first with `bun install --frozen-lockfile`, then put `build/release-local` on `PATH` and run `bun run build:release:local` from the source root. The object-only relink path does not require `node_modules`.

This bundle is provided to support the LGPL relinking requirement. The packaging's independent validation has passed for Fedora 44/45 on x86_64 and aarch64: it modifies JavaScriptCore, rebuilds the affected object, relinks Bun, and runs runtime smoke checks. See the recorded validation in `packaging/relinking-status` and the linked GitHub Actions run in the repository README. This is packaging validation, not a third-party legal certification.
