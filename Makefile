.PHONY: up down logs backend-test frontend-build clean
up:
	docker compose up --build
down:
	docker compose down
logs:
	docker compose logs -f --tail=150
backend-test:
	cd backend && pytest -q
frontend-build:
	cd frontend && npm install && npm run build
clean:
	docker compose down -v
