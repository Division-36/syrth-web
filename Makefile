PYTHON ?= python3
export PYTHONPATH := ..:$(PYTHONPATH)

.PHONY: run test lint openapi

# Local development server (synchronous scan, filesystem/SQLite store).
run:
	$(PYTHON) -m syrth_web.server --host 127.0.0.1 --port 8765

test:
	$(PYTHON) -m pytest tests -q -o addopts=

lint:
	$(PYTHON) -m ruff check syrth_web tests

# Validate the API description (needs openapi-spec-validator and pyyaml).
openapi:
	$(PYTHON) -c "import yaml; from openapi_spec_validator import validate; validate(yaml.safe_load(open('openapi.yaml'))); print('openapi.yaml is valid')"
