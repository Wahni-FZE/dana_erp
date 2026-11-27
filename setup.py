from pathlib import Path
from runpy import run_path

from setuptools import find_packages, setup

root = Path(__file__).resolve().parent
version = run_path(str(root / "dana_erp" / "__init__.py"))["__version__"]

setup(
    name="dana_erp",
    version=version,
    description="Dana ERP customizations and stock operations",
    packages=find_packages(),
    include_package_data=True,
    install_requires=(root / "requirements.txt").read_text().splitlines(),
)
