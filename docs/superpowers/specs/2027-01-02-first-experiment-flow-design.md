# First experiment flow (rest of U8)

**Status:** Approved by the maintainer on 2027-01-02.

## Why

Phase 1 needs evidence that a beginner can finish a first experiment in ten minutes or less (`05_ROADMAP.md`). A keyboard-only try-out on 2027-01-02 showed what gets in the way:

- Run sits below the code: under the fold at 1280×900, and about two screens down at 390×844.
- Pressing Run drops keyboard focus to the page, and the badge never says "Running (Simulator)".
- The welcome, "Try changing something" and term definitions from `07_UX_SPEC.md` are missing.

## Goals

A beginner sees the circuit, Run and the results together. Everything works with a keyboard alone, and tests prove it in a real browser. The maintainer has a script for testing with beginners.

**Non-goals:** hardware, sharing, new templates, hosted models, reopening saved experiments, U6, U7. The record schema stays at `1.1.0`. The usability sessions need real people and are not part of this work.

## Approaches

| Option | Trade-off |
|---|---|
| **A. Code closed, below the results (chosen)** | Editing takes one more click |
| B. Code open, below the results | Nothing is hidden, but the page stays long |
| C. One step per screen | Most guidance, but a bigger rebuild that slows returning users |

A was chosen because beginners do not need the code to finish, and people who edit still have all of it in one place.

## Design

```
Welcome: what this is; private, simulator only
Circuit → What to expect → [Run]
Results → What this means → Try changing something
▸ See and edit the code (with its own Run button)
Compare runs · Download notebook
```

- **Welcome:** a few lines above the workspace, shown only until an experiment is open.
- **Code:** closed when an experiment opens. Code, validation and "What changed?" are inside, with a Run button that follows the same rules as the main one.
- **While running:** the badge says "Running (Simulator)", and "Validating" during a check. Screen readers announce both. Focus moves to the results when they arrive.
- **Try changing something:** after a current, finished run. It offers the template's suggestions, which open straight away, and a button that goes to the Shots box.
- **Definitions:** terms in beginner explanations, and "shots" beside its box, open a short definition that can be closed.
- **Keyboard tests:** Playwright, as a development dependency, and one CI job that runs on every pull request.
- **Beginner test script:** five people, one task, no help. It records time to first result, whether they finished, and one question about what the result means. Targets from `03_GOALS.md`: median of 10 minutes or less, 70% finishing and 70% understanding.

## Calls made while writing this up

- Opening an experiment moves focus to the circuit. Otherwise a keyboard user tabs past every template to reach Run, and a phone user has to scroll to find it.
- Buttons stay focusable while a request is in progress. A disabled button drops focus, which is the fault described above.
- Progress text names what is happening. Today Generate says "Translating to Qiskit..." even during a run.
- With five people, 70% means at least four. Five sessions can show serious problems, but they do not prove a rate for all beginners.
