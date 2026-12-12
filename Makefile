.PHONY: validate build-index check-index test-registry test-worker test build-wasm clean

PYTHON ?= python3
NODE ?= node
DIST_DIR ?= dist

validate:
	$(PYTHON) scripts/registry.py validate

build-index:
	$(PYTHON) scripts/registry.py build

check-index:
	$(PYTHON) scripts/registry.py build --check

test-registry:
	$(PYTHON) -m unittest discover -s scripts -p "test_*.py" -v

test-worker:
	$(NODE) --test worker/test/worker.test.mjs

test: test-registry test-worker

build-wasm:
	mkdir -p $(DIST_DIR)/demo-wasm-plugin
	cd official/demo-wasm-plugin && GOOS=wasip1 GOARCH=wasm go build -buildmode=c-shared -ldflags="-s -w" -o ../../$(DIST_DIR)/demo-wasm-plugin/plugin.wasm .

clean:
	rm -rf $(DIST_DIR)
