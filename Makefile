API := services/api
WEB := apps/web

.PHONY: setup check check-api check-web check-api-types check-copy test dev dev-api dev-web e2e e2e-full gen-api audit

setup: ## 의존성 설치 (uv, pnpm, Node 20+ 필요)
	cd $(API) && uv sync
	cd $(WEB) && pnpm install --frozen-lockfile
	mkdir -p storage
	@if git rev-parse --git-dir >/dev/null 2>&1; then \
		cd $(API) && uv run pre-commit install; \
	fi

check: check-api check-web ## 린트·타입·단위 테스트 (PR 전 필수)

check-api:
	cd $(API) && uv run ruff check .
	cd $(API) && uv run ruff format --check .
	cd $(API) && uv run mypy
	cd $(API) && uv run lint-imports
	cd $(API) && uv run pytest tests/unit tests/property tests/scenario tests/golden

check-web:
	cd $(WEB) && pnpm lint
	cd $(WEB) && pnpm typecheck
	cd $(WEB) && pnpm format:check
	cd $(WEB) && pnpm test
	$(MAKE) check-api-types
	$(MAKE) check-copy

check-api-types: ## lib/api/types.ts가 API의 OpenAPI와 같은지 (T-031). 다르면 make gen-api 후 커밋
	cd $(WEB) && pnpm gen:api:check

check-copy: ## 화면 문자열의 금지 표현 검사 (docs/40 §6 "검사 범위", T-037). 스크립트 린트도 같이
	cd $(API) && uv run ruff check --config pyproject.toml ../../scripts
	cd $(API) && uv run ruff format --check --config pyproject.toml ../../scripts
	cd $(API) && uv run python ../../scripts/check_copy.py

test: ## 전체 테스트 (통합 테스트 포함 — docker compose up -d db 필요)
	cd $(API) && uv run $(if $(wildcard .env),--env-file ../../.env) pytest
	cd $(WEB) && pnpm test

dev: ## 로컬 실행 (API :8000, 웹 :3000). DB는 docker compose up -d db
	$(MAKE) -j2 dev-api dev-web

dev-api:
	cd $(API) && uv run $(if $(wildcard .env),--env-file ../../.env) uvicorn app.main:app --reload --port 8000

dev-web:
	cd $(WEB) && pnpm dev

e2e: ## Playwright
	cd $(WEB) && pnpm exec playwright install chromium
	cd $(WEB) && pnpm e2e

# 떠 있는 실제 스택에 대고 돈다 — 스택 띄우기·마이그레이션·시드 순서는 ci.yml e2e-full과 docs/50 §8.
# 주소는 E2E_FULL_WEB_URL·E2E_FULL_API_URL(기본 docker compose의 :3000·:8000), 관리자는 시드와 같은
# E2E_ADMIN_USERNAME·E2E_ADMIN_PASSWORD(시험용 값). 숨김이 남으므로 다시 돌릴 때는 웹을 띄운 채 시드부터 다시
# 넣는다(WEB_REVALIDATE_URL·REVALIDATE_SECRET을 주면 시드가 웹 캐시도 지운다 — 못 지우면 종료 코드 1)
e2e-full: ## 실제 스택 Playwright — 정정 요청 → 숨김 → 재생성 → 화면 반영 (docs/50 §8, T-037)
	cd $(WEB) && pnpm exec playwright install chromium
	cd $(WEB) && pnpm e2e:full

gen-api: ## OpenAPI → TS 타입
	cd $(WEB) && pnpm gen:api

audit: ## 의존성 취약점 검사(pip-audit·pnpm audit, docs/50 §8 security — T-082). 무시 목록 없음
	cd $(API) && uv export --frozen --no-hashes --no-emit-project -o .audit-requirements.txt -q \
	  && uvx pip-audit@2.10.1 -r .audit-requirements.txt --no-deps --disable-pip --progress-spinner off; \
	  status=$$?; rm -f .audit-requirements.txt; exit $$status
	cd $(WEB) && pnpm audit
