# 00_PROJECT.md

## What is QuantumUI?

QuantumUI is an open-source, no-code interface that lets anyone — regardless of programming or physics background — design, run, and understand real quantum computing experiments. Users interact through a simple web GUI: pick a template, describe an experiment in plain English, and QuantumUI converts that natural-language prompt into inspectable Qiskit code through a swappable model adapter. Across its roadmap, QuantumUI is designed to support self-hosted/open models or user-provided API keys and to run generated circuits on a local simulator first, with IBM Quantum hardware or other supported quantum backends added only through explicit user confirmation.

QuantumUI is explicitly not a cybersecurity or cryptography tool. It is an education and experimentation platform aimed at curious non-experts: students, hobbyists, artists, and researchers outside the quantum field who want to learn by doing rather than by reading a textbook first.

### Current Release vs. Long-Term Vision

Today (`v0.1.0` local simulator lab), QuantumUI uses an offline template matcher and executes exclusively on the local Qiskit Aer simulator. Self-hosted/open language models, user-provided hosted-model API keys, reviewed GitHub commits, external quantum hardware backends, opt-in community datasets, social sharing, and draft research bundles are phased roadmap capabilities rather than active features — see `STATUS.md` and `05_ROADMAP.md` for what is active today.

## Why It Exists

Quantum computing today is gated behind Python fluency and Qiskit's API surface. That gate excludes far more people than it lets in. QuantumUI removes the gate. Every experiment a user runs is automatically documented (what was tried, what circuit was generated, what the results were) and saved privately on the user's machine by default. In later opt-in phases, users will be able to connect a GitHub repository for reviewed, explicit experiment commits (Phase 3) or export a local draft reproducibility/research package (Phase 6); QuantumUI never automatically commits to GitHub and never automatically submits experiments to arXiv or any journal.

## The Three Pillars

1. **Accessibility** — Templates, a suggestion-driven prompt box, natural-language-to-Qiskit conversion, and dual support for Google Colab / Jupyter notebooks so users can go as deep as they want, whenever they want.
2. **Openness** — Open-source core, bring-your-own-LLM or bring-your-own-API-key, connects to IBM Quantum or any other backend. No vendor lock-in.
3. **Community Dataset** — Every public experiment (prompt → generated code → hardware result) becomes part of a growing, shareable dataset. Social media is used deliberately to demystify quantum computing and grow this dataset, turning curiosity into a research asset for the entire community — including IBM and other hardware providers.

## Who This Is For

- A student who has never written Python but wants to see superposition happen for real.
- A researcher who wants to prototype an idea in plain English before writing formal Qiskit.
- A hobbyist who wants to post "I ran a real quantum experiment" on social media.
- A future ML researcher who wants a large, labeled, natural-language-to-quantum-circuit dataset that doesn't yet exist at scale.

## What Success Looks Like

A non-programmer runs their first quantum circuit on the local simulator within 10 minutes of opening QuantumUI, understands what happened because the explanation is written in plain language, saves or exports a private reproducible notebook, and — in later opt-in phases — can explicitly confirm a real hardware run or share an experiment to help improve quantum tooling for everyone.

## Where to Read Next

Read `01_VISION.md` for the long-term direction, then `AGENTS.md` if you are an AI agent building this project.
