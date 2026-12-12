#!/bin/bash
# Ubuntu 26.04 x86_64. Install only in the operator's account.
set -euo pipefail
umask 077
export PATH="$HOME/.cargo/bin:$PATH"
root="$HOME/.local/share/qtree-tools/v1"
mkdir -p "$root"; cd "$root"
rustup toolchain install 1.95.0 --profile minimal --component rust-analyzer,llvm-tools-preview,rust-src
python3 -m venv venv
venv/bin/python -m pip install --only-binary=:all: coverage==7.18.0 nodejs-wheel==24.19.0 nodejs-wheel-binaries==24.19.0 tree-sitter==0.27.0 tree-sitter-rust==0.24.2 tree-sitter-javascript==0.25.0 tree-sitter-typescript==0.23.2 tree-sitter-c==0.24.2 tree-sitter-cpp==0.23.4
export PATH="$root/venv/bin:$PATH"
npm install --ignore-scripts --no-fund --no-audit --save-exact typescript@5.9.3 pyright@1.1.414
mkdir -p clang; cd clang
for name in clang-21 llvm-21 libclang-cpp21 libclang-common-21-dev libclang-rt-21-dev libllvm21 libclang1-21; do
  apt-get download "$name=1:21.1.8-6ubuntu1"
done
for p in *.deb;do dpkg-deb -x "$p" .;done
