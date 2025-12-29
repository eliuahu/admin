PYTHON ?= python3
PORT ?= 8001
APP ?= blog_admin:app

.PHONY: install run

install:
$(PYTHON) -m pip install -r requirements.txt

run:
uvicorn $(APP) --reload --port $(PORT)
