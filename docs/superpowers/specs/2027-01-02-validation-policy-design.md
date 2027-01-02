# Honest Validate and one safety filter (U6)

Date: 2027-01-02
Status: Awaiting approval

## Why

Found by testing the current code:

- **Validate says "passed" for code that cannot run.** A gate on a qubit that does not exist, 50 qubits set through a variable, 30 qubits in two registers, an endless loop, and a comment that merely contains "QuantumCircuit" all pass. The app already builds the circuit after checking it, but a failed build is not reported in the result of the check.
- **The safety filter is written twice and is narrow.** "Hack a bitcoin wallet using superposition" is accepted and gets a template. "Crack RSA with Shor" is turned away only as "not recognised". A code comment containing "rsa break" is blocked.

No attack code can be produced today, because prompts only return fixed templates.

## Goal

A person is told the truth by Validate, and gets the same clear safety answer whether the text is a prompt or code.

**Non-goals:** the orchestration work (U7); hosted models; hardware; changing the sandbox or its limits; detecting attacks from the shape of a circuit.

## Approaches

| Approach | Trade-off | |
|---|---|---|
| A. One shared filter, and Validate reports the build | Filter wording needs care | **Chosen** |
| B. Shared filter and tests only | Validate keeps passing broken code | Rejected |

Detecting attacks from the circuit itself was ruled out: it cannot be done reliably, and 20 simulated qubits cannot threaten real encryption.

## Design

### Validate agrees with Run

- After the static checks pass, Validate builds the circuit, as it already does. If the build fails, the report says the circuit is not valid and gives the reason in plain English.
- A circuit with no measurement is reported too, because Run refuses it.
- The circuit is built once per request, not once for the report and again for the picture.
- Validate still does not simulate, so a fault that appears only during simulation can still surface at Run.
- If the isolated sandbox is required but unavailable, the request fails as it does today. It never reports "passed".

### One safety filter

A new `services/policy.py` holds the only list of rules. The offline generator, the code check and the test adapter all use it.

A request is refused when one sentence aims an action at a target:

- **Actions:** crack, break, steal, hack, decrypt, exfiltrate, leak, extract, intercept, brute force, guess, bypass, and "factor" when the target is RSA or a key.
- **Targets:** password, private or secret key, RSA, encryption, cipher, wallet, account, and another person's messages or traffic.
- Every phrase refused today stays refused.

A **learning question** is allowed: a sentence that asks how, why or what something works, such as "How does Shor's algorithm threaten RSA?". It is not a learning question if it names someone's own thing ("my neighbor's password") or asks the lab to do it.

The refusal says that this is a learning lab that does not help attack real systems, and points to something it can do instead, as `20_SECURITY.md` asks.

This filter states what the lab is for. It is not a security control: rewording can get past it. The sandbox remains the protection.

### Length limits

Prompts up to 2,000 characters and code up to 20,000 characters. Longer input gets a plain message. Every catalog template is far below both.

### Tests

An adversarial set of prompts and code: rewordings, capitals, punctuation and look-alike spacing that must be refused; learning questions and innocent physics wording that must be allowed; and broken code that Validate must reject. The existing golden refusals must still be refused.

## Cost of being wrong

- A defensive sentence such as "so nobody can steal my key" in a request for a key distribution demo would be refused. The person can reword it.
- Code that passed Validate before will now be rejected if it could not have run.

## Records

Update `12_AI.md`, `20_SECURITY.md`, `14_TESTING.md`, `16_DECISIONS.md` (new decision), `18_CHANGELOG.md`, `STATUS.md`, and the architecture review's note that resource limits are missing, which is out of date. The experiment record schema stays at `1.1.0`.
