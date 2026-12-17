#!/usr/bin/env bash
#
# Build a RocksDB release from source and stage its installation, for the CI
# workflows that test against a RocksDB of their own (build.yml,
# freethreading.yml).
#
# Usage:
#   [CFLAGS=...] [CXXFLAGS=...] [LDFLAGS=...] ./contrib/ci/build-rocksdb.sh TAG STAGE
#
#   TAG     RocksDB release to build, e.g. v11.14.0.
#   STAGE   directory that receives what `make install-shared` puts under
#           /usr/local: the headers, librocksdb.so and rocksdb.pc. It is what
#           the workflows cache. To install it:
#               sudo cp -dR STAGE/usr/local/. /usr/local/ && sudo ldconfig
#
# Environment:
#   CFLAGS, CXXFLAGS   extra compiler flags, e.g. those of a sanitizer.
#   LDFLAGS            extra flags for linking librocksdb.so, which RocksDB's
#                      Makefile does without the compiler flags: -s, to strip
#                      the library, belongs here.
set -euo pipefail

tag=$1
stage=$2

src=$(mktemp -d)
trap 'rm -rf "$src"' EXIT
git clone --depth 1 --branch "$tag" https://github.com/facebook/rocksdb "$src"

# RocksDB up to 10.2 uses uint64_t in a few headers that do not include
# <cstdint>, which GCC stopped letting pass with version 15.
export CXXFLAGS="${CXXFLAGS:-} -include cstdint"
# No -march=native: the library is cached and then runs on other machines.
export PORTABLE=1

make -C "$src" -j "$(nproc)" shared_lib
# Run with the variables of the build above: from 11.8 on, RocksDB's Makefile
# stops when it is run with other compiler flags than the ones that its object
# files were built with.
make -C "$src" install-shared DESTDIR="$stage"
