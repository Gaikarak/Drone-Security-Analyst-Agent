# Security policy

Please report vulnerabilities privately through GitHub: **Security -> Report a vulnerability** on this repository. Do not open a public issue for them.

Running this project:

- The LLM key is read from the environment (`OPENROUTER_API_KEY`); never commit it. The 10 scenarios are sample data. Treat real footage or incident data as sensitive and keep it out of the repository.
- Secrets (API keys, tokens) belong in environment variables, never in the repository. CodeQL and Dependabot are enabled on this repository.
