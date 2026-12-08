# One-time repository clean-up for the Super Admin build. Run from the repo root
# in PowerShell (Windows):   powershell -ExecutionPolicy Bypass -File cleanup_repo.ps1
# Only removes files from GIT. Your local copies on disk are kept (--cached).

# 1) Employee payslips, vendor agreements and invoices that were committed (personal / financial data)
git rm -r --cached --ignore-unmatch app/private_uploads
git rm -r --cached --ignore-unmatch app/static/uploads/payslips app/static/uploads/vendor_agreements app/static/uploads/vendor_invoices
git rm -r --cached --ignore-unmatch backend/app/static/uploads/payslips/*.pdf backend/app/static/uploads/vendor_agreements/*.pdf backend/app/static/uploads/vendor_invoices/*.pdf

# 2) Committed Python virtual environment and compiled files
git rm -r --cached --ignore-unmatch backend/venv312
git rm -r --cached --ignore-unmatch seed_data/__pycache__ tests/__pycache__

# 3) Stray copy of a migration
git rm --cached --ignore-unmatch "migration_company_specific_payslips copy.sql"

git add .gitignore
git commit -m "Remove committed employee files, venv and stray files; ignore uploads"

Write-Host ""
Write-Host "Done. The PDFs are still in old commits - see SUPER_ADMIN_BUILD.md 'Purge history'."
Write-Host "The stale root copy (app/, config.py, run.py, migrations at the root) is NOT removed here;"
Write-Host "remove it only after confirming the server runs from backend/ (see SUPER_ADMIN_BUILD.md)."
