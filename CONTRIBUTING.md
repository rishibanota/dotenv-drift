# Contributing

Thanks for contributing to `dotenv-drift`!

## Local setup

```bash
git clone https://github.com/rishibanota/dotenv-drift.git
cd dotenv-drift
pip install -e ".[dev]"
pytest -q
```

## Guidelines

- **Keep runtime dependencies at zero** (Python stdlib only).
- **Never store or print secret values** anywhere in models, logs, or formatters.
- Add unit tests for every new language pattern, config flag, or formatter change.
