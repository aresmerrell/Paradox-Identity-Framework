# Contributing to PIF

PIF is a living project, and everyone is welcome to help improve it. You don't need to be a programmer to contribute: a clear counterexample in plain language is just as useful as a code fix.

## Try to break it

Think PIF gets a human, an animal, or an AI wrong? Tell us. Find a case where PIF gives the wrong band, apply the same test to a human and an AI and see whether the results are fair, or challenge one of the ideas behind it.

- Check the [known weaknesses and patches](PIF_3.6_PATCHES.md) to see whether the problem is already recorded. If it is, you're still welcome to add a new example.
- [Submit a counterexample](https://github.com/aresmerrell/Paradox-Identity-Framework/issues/new?template=counterexample.yml) with the system, the band you expected, the band PIF gave, and your inputs.
- For open debate, questions, or early ideas, use [Discussions](https://github.com/aresmerrell/Paradox-Identity-Framework/discussions).

## Run the tests

PIF's scorers use only the Python standard library.

```bash
git clone https://github.com/aresmerrell/Paradox-Identity-Framework.git
cd Paradox-Identity-Framework
python3 pif35.py
python3 -m unittest discover -s tests -v
```

If you have pytest installed, `python3 -m pytest -q` runs the same tests. GitHub Actions also runs them automatically on every push and pull request.

## Small fixes and bigger changes

- **Small fixes**, such as typos, clearer wording, or an added test, can be sent directly as a pull request against `main`.
- **Bigger changes**, such as a new protocol, a change to a scoring formula, or anything that changes a stable 3.5 result, should be discussed first in [Discussions](https://github.com/aresmerrell/Paradox-Identity-Framework/discussions) or proposed as an addition to the patch list. Open a pull request so Jarrod can review it before it is merged.

PIF 3.5 (`pif35.py`) is the stable version. The 3.6 patches for known weaknesses are in `pif36.py`. If your change affects scoring, please add a test and say which results change.

PIF is released under the [Apache-2.0 license](LICENSE).
