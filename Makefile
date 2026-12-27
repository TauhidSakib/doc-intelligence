.PHONY: up down logs test test-local dataset eval stress reset reembed models eval-deps

# Python used for the host-side scripts (e.g. make eval PY=python on Windows)
PY ?= python3

up:            ## build and start everything (UI :3000, API :8000)
	@test -f .env || cp .env.example .env
	docker compose up -d --build

down:
	docker compose down

logs:
	docker compose logs -f api worker

models:        ## pull the local models used by default
	ollama pull qwen2.5:7b && ollama pull qwen2.5vl:7b

test:          ## full test suite inside the API container (unit + API/integration against Postgres)
	docker compose exec -T -e TEST_DATABASE_URL=postgresql+psycopg://docintel:docintel@db:5432/docintel_test api \
		python -m pytest -p no:cacheprovider --junitxml=/tmp/junit.xml
	docker compose cp api:/tmp/junit.xml eval/results/junit.xml
	$(PY) eval/junit_to_md.py eval/results/junit.xml eval/results/TEST_RESULTS.md

eval-deps:     ## Python packages for the dataset/eval scripts (run on the host)
	$(PY) -m pip install -r eval/requirements.txt

dataset:       ## generate the labelled synthetic dataset + fetch the public test set
	$(PY) eval/generate_dataset.py --out eval/dataset --n 40
	$(PY) eval/fetch_public.py --out eval/dataset/public

eval:          ## end-to-end evaluation through the running API -> eval/results/REPORT.md
	$(PY) eval/run_eval.py

stress:        ## 1000-page PDF through the running API
	$(PY) eval/stress_test.py --pages 1000 --scanned 0.3

reset:         ## wipe all processed data (keeps containers)
	docker compose exec -T db psql -U docintel -d docintel -c \
		"TRUNCATE documents, invoices, pages, validation_issues, corrections, processing_events CASCADE"

reembed:       ## recompute all embeddings after changing the embedding model
	docker compose exec -T api python -m app.reembed
