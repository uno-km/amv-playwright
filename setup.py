# Copyright (c) 2026 Uno Kim / AMEVA Foundation. All rights reserved.
# SPDX-License-Identifier: Apache-2.0 OR Commercial-License
import os
from setuptools import setup, find_packages

long_description = ""
if os.path.exists("README.md"):
    try:
        with open("README.md", encoding="utf-8") as f:
            long_description = f.read()
    except Exception:
        long_description = "Production-grade automated Playwright integration and runtime optimizer for Android Termux"

setup(
    name="amv-playwright",
    version="2.0.3",
    description="Production-grade Playwright & Chromium browser automation and stealth runtime optimizer for Android Termux (Dual-Engine Python & Node.js)",
    long_description=long_description,
    long_description_content_type="text/markdown",
    author="uno-km (AMEVA Foundation)",
    author_email="amv.foundation.kr@gmail.com",
    url="https://github.com/uno-km/amv-playwright",
    project_urls={
        "Documentation": "https://ameva.pro/lib/playwright/",
        "npm Package": "https://www.npmjs.com/package/amv-playwright",
        "Bug Tracker": "https://github.com/uno-km/amv-playwright/issues",
        "Source": "https://github.com/uno-km/amv-playwright",
    },
    license="MIT",
    keywords=["playwright", "termux", "android", "chromium", "automation", "web-scraping"],
    packages=find_packages(),
    package_data={
        "amv_playwright": ["py.typed"],
    },
    include_package_data=True,
    install_requires=[
        "pyee>=8.1.0,<=13.0.0",
        "typing-extensions>=4.0.0,<5.0.0",
    ],
    extras_require={
        "greenlet": ["greenlet>=3.1.1,<4.0.0"],
        "playwright": ["playwright>=1.40.0"],
    },
    entry_points={
        'console_scripts': [
            'amv-playwright=amv_playwright.cli_protocol:main',
            'amv-playwright-install=amv_playwright.installer:install_command',
            'amv-playwright-patch=amv_playwright.patcher:patch_command',
            'amv-playwright-doctor=amv_playwright.installer:doctor_command',
            'amv-playwright-reap=amv_playwright.reaper:reap_command',
        ],
    },
    classifiers=[
        "Programming Language :: Python :: 3",
        "Programming Language :: Python :: 3.8",
        "Programming Language :: Python :: 3.9",
        "Programming Language :: Python :: 3.10",
        "Programming Language :: Python :: 3.11",
        "Programming Language :: Python :: 3.12",
        "License :: OSI Approved :: MIT License",
        "Operating System :: POSIX :: Linux",
        "Environment :: Console",
        "Topic :: Software Development :: Testing",
        "Topic :: Internet :: WWW/HTTP :: Browsers",
        "Intended Audience :: Developers",
    ],
    python_requires=">=3.8",
)
