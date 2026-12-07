# Security and privacy

## Scope
This public repository contains research code and methodology documents only. It holds:
- no exchange API keys, webhook keys, signing keys or salts;
- no account, portfolio or order data (the files in `examples/portfolio/` are labelled EXAMPLE and are fictional);
- no personal contact details.

The live advisory system that this research feeds is private and is not part of this repository.

## Reporting a problem
If you find a security issue, or anything that looks like private data in this repository, please open a
GitHub issue **without** pasting the sensitive content, or use GitHub's private vulnerability reporting
if it is enabled for the repository. Please don't post secrets or personal data in public issues.

## Safety rules for contributors
- Never commit credentials, `.env` files, key files, portfolio CSVs, alert logs or email addresses.
- The `.gitignore` blocks the common cases, but check `git status` before every commit.
- The walk-forward engine refuses to read portfolio paths by design. Don't weaken that check.
