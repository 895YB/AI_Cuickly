# ADR 0002 — Frontend toolchain: Vite 7 with WebAssembly Rollup

**Date:** 2026-12-09 · **Status:** Accepted (revisit at Phase 13 or when the dev machine changes)

## Context
The primary development machine runs Windows 11 with **Smart App Control enforced**, and has no Docker or WSL.
Smart App Control blocks unsigned native Node add-ons. During setup:
- Vite 8's bundler binary (`@rolldown/binding-win32-x64-msvc`) was blocked. Its WASI fallback cannot resolve Windows paths.
- Vite 7's Rollup native binary (`@rollup/rollup-win32-x64-msvc`) was blocked.
- esbuild, Tailwind's oxide and lightningcss were allowed.

## Decision
Use **Vite 7** and override `rollup` with **`@rollup/wasm-node`** (the official WebAssembly build) through `overrides` in
`frontend/package.json`. The toolchain then behaves the same on every OS, CI and Docker.

## Consequences
- Production builds are somewhat slower than with native Rollup. That is negligible at the current size.
- We are one major version behind Vite. Moving to Vite 8 (Rolldown) is a small change once the development environment allows native binaries (Docker Desktop, WSL, or a machine without the policy).
- Vitest 5 supports Vite 7, so testing is unaffected.
