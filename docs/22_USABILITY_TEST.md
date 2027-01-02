# 22_USABILITY_TEST.md

## Purpose

This is the script for testing the first experiment with beginners. Its results are the evidence for the Phase 1 exit criterion in `05_ROADMAP.md`: beginners can complete the main flow in ten minutes or less. Targets come from `03_GOALS.md`.

**No sessions have been run yet.** Automated tests and the team's own try-outs are not evidence for this criterion.

## Who

Five adults who have not used Qiskit and have not studied quantum computing. Ask each person; do not assume. Test one person at a time, on a laptop or desktop computer.

## Before each session

The person should not have to install anything.

1. Start the frontend as described in `README.md`.
2. Start the backend with a new, empty data folder, so the person does not see earlier experiments. Use a different folder name for each person.

   macOS/Linux:
   ```bash
   QUANTUMUI_DATA_DIR=/tmp/quantumui-p1 .venv/bin/python -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000
   ```

   Windows PowerShell:
   ```powershell
   $env:QUANTUMUI_DATA_DIR = "$env:TEMP\quantumui-p1"
   .\.venv\Scripts\python.exe -m uvicorn app.main:app --app-dir backend --host 127.0.0.1 --port 8000
   ```
3. Before the first person, use a folder named `quantumui-check` and run one experiment to make sure everything works. Then restart with the folder for that person.
4. Open http://localhost:5173 and check that the welcome is showing. Hide the screen until the person is ready.

## Consent and privacy

Tell the person that they can stop at any time, and ask whether they agree to take part. Record only a number, P1 to P5. Do not record names, contact details, audio, or video. Keep the sheet private. Only the totals and a short, anonymous list of problems go into this public repository.

## What to say

Read this aloud, then start the timer when they first see the page:

> This page lets you try quantum experiments. Please use it to run an experiment in which two qubits are linked, and then tell me what the result means. I am testing the page, not you. I can't help, but please say what you are thinking.

Do not explain, point, or answer questions about the page. If they ask, say: "What would you do if I weren't here?"

## Timing

Stop the timer when a simulator result for two linked qubits is on the screen. That is a Bell state, with or without noise. A run of a different experiment does not count, but let the person carry on.

If 15 minutes pass first, end the session, thank them, and record "not finished".

## One question

With the result still on the screen, ask:

> What does your result tell you about the two qubits?

Write down their words before you mark the answer.

- **Correct:** the two qubits give the same result as each other. If they ran the noisy version: they usually give the same result.
- **Not correct:** anything else, including repeating words from the page, such as "they are entangled", without saying what that means for the results.

If the person did not finish, leave the question out and count the answer as not correct.

## Recording sheet

| Person | Finished? | Time to result | Answer, in their words | Correct? | Where they got stuck |
|---|---|---|---|---|---|
| P1 | | | | | |
| P2 | | | | | |
| P3 | | | | | |
| P4 | | | | | |
| P5 | | | | | |

## Reading the results

| Measure | Target |
|---|---|
| Median time to result, counting "not finished" as more than 10 minutes | 10 minutes or less |
| People who finished | At least 4 of 5 |
| People who answered correctly | At least 4 of 5 |

The goal is 70%. With five people, 3 is 60% and 4 is 80%, so the target is 4.

If a target is missed, or two people get stuck in the same place, fix the cause and test again with new people. Someone who has already seen the page is no longer a beginner.

Five sessions are good at finding serious problems. They do not measure how all beginners would do, so report the counts ("4 of 5 finished"), not a percentage.

## Recording the outcome

Add the date, the version tested, the three results, and the list of problems to `STATUS.md`. Only then can the Phase 1 usability criterion be marked as met or missed.
