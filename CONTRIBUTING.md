# Git Workflow

## Branches
- `main` – stable, always runnable. Only updated by merging `develop` (or hotfixes).
- `develop` – integration branch for finished features.
- `feature/<short-name>` – one branch per feature (e.g. `feature/equipment-returns`).
- `fix/<short-name>` – bug fixes.

## Day-to-day
```bash
git checkout develop && git pull
git checkout -b feature/my-change
# ...edit...
git add -p
git commit -m "feat: add overdue equipment reminder"
git checkout develop && git merge --no-ff feature/my-change
```

## Commit messages
`type: short summary` where type is one of `feat`, `fix`, `docs`, `refactor`, `style`, `test`, `chore`.

## Never commit
`db.sqlite3`, `private_media/` (student ID cards), `data.json` (user dumps / password hashes), `.env`, `__pycache__/`.
Use `python manage.py migrate` to build a fresh DB, and `createsuperuser` for an admin.

## Remote
```bash
git remote add origin <your-repo-url>
git push -u origin main develop
```
