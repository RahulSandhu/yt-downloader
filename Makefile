PYTHON      = .venv/bin/python
RUFF        = .venv/bin/ruff
PYINSTALLER = .venv/bin/pyinstaller

RELEASE_DIR = dist/release
ARCHIVE     = $(RELEASE_DIR)/yt-downloader-linux-x86_64.tar.gz

export PYTHONPATH = src

.PHONY: help all clean ruff build run

help:
	@echo "Available targets:"
	@echo " make help  - Show available targets"
	@echo " make all   - Run the full workflow"
	@echo " make clean - Remove build artifacts"
	@echo " make ruff  - Lint code"
	@echo " make build - Build release archive"
	@echo " make run   - Run the application"

all:
	@$(MAKE) --no-print-directory clean
	@$(MAKE) --no-print-directory ruff
	@$(MAKE) --no-print-directory build

clean:
	@echo "Cleaning build artifacts..."
	@rm -rf build/ dist/ src/*.egg-info .ruff_cache/

ruff:
	@echo "Running ruff..."
	@$(RUFF) check .

build:
	@echo "Building release archive..."
	@$(PYINSTALLER) main.spec
	@mkdir -p $(RELEASE_DIR)
	@mv dist/yt-downloader $(RELEASE_DIR)/yt-downloader
	@tar czvf $(ARCHIVE) -C $(RELEASE_DIR) yt-downloader

run:
	@echo "Running application..."
	@$(PYTHON) -m yt_downloader.main
