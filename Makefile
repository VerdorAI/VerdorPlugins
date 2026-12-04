.PHONY: validate build-index check-index build-wasm clean

PYTHON ?= python3
DIST_DIR ?= dist

validate:
	$(PYTHON) scripts/registry.py validate

build-index:
	$(PYTHON) scripts/registry.py build

check-index:
	$(PYTHON) scripts/registry.py build --check

build-wasm:
	mkdir -p $(DIST_DIR)/demo-wasm-plugin
	cd official/demo-wasm-plugin && GOOS=wasip1 GOARCH=wasm go build -buildmode=c-shared -ldflags="-s -w" -o ../../$(DIST_DIR)/demo-wasm-plugin/plugin.wasm .

clean:
	rm -rf $(DIST_DIR)
