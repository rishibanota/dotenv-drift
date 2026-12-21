# Security Policy

## Secret-Handling Guarantee

`dotenv-drift` is designed so secret values are **never stored, returned, logged, or transmitted**:

- When reading `.env` or `.env.example`, raw values are discarded immediately after parsing key names (and, for template files only, checking high-confidence regex patterns without saving the matched text).
- No network requests are ever made by the CLI.
- All outputs (`text`, `json`, `markdown`, `github`, `sarif`) contain only key names, line numbers, and file paths.

## Reporting a Vulnerability

Please email **rishibanota837@gmail.com** with reproduction details instead of opening a public issue if you discover any way a secret value could leak or a parser/action vulnerability exists.
