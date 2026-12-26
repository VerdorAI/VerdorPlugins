.PHONY: validate build-index check-index test-registry test-worker test-go test build-wasm clean

PYTHON ?= python3
NODE ?= node
GO ?= go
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

test-go:
	$(GO) vet ./... && $(GO) test ./...

test: test-registry test-worker test-go

build-wasm:
	mkdir -p $(DIST_DIR)/demo-wasm-plugin/wasm
	cd official/demo-wasm-plugin && GOOS=wasip1 GOARCH=wasm $(GO) build -buildmode=c-shared -ldflags="-s -w" -o ../../$(DIST_DIR)/demo-wasm-plugin/wasm/plugin.wasm .

clean:
	rm -rf $(DIST_DIR)
