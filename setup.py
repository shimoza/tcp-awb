"""The packaging that pyproject.toml cannot say (B-138, 2026-12-11): the rule lists of rules/ go into the wheel as
awb/_rules, so `pip install` of the release zip gives a working `awb clean` without a clone (awb/rulesdir.py finds
them there), and the data files of the package go with it."""
from setuptools import find_namespace_packages, setup

setup(packages=find_namespace_packages(include=["awb", "awb.*"]) + ["awb._rules"],
      package_dir={"awb._rules": "rules"},
      package_data={"awb._rules": ["*.txt", "*.tsv", "*.md"], "awb.winlab": ["*.ps1"],
                    "awb.tcp.web": ["*.html", "fonts/*"]})
