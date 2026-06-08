.PHONY: install dev test test-all bench

install:
	pip install -e .
	pip install -r requirements.txt

dev:
	python -m trbc

test:
	pytest tests/unit -v

test-all:
	pytest tests/ -v

bench:
	python scripts/bench_latency.py
