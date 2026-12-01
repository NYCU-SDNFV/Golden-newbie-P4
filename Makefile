SHELL := /usr/bin/env bash
COMPOSE ?= docker compose
CONTAINER ?= lab4
GROUPS := a1 a2 b1 b2 b3 b4 b5
export CONTAINER
.NOTPARALLEL:

.PHONY: help pretest build up down compile deploy apply-cli status cli-s1 cli-s2 shell logs clean policy test test-offline check-update update a b report git $(GROUPS)

help:
	@printf '%s\n' \
	  'make pretest                  Diagnose the Docker engine host (non-scoring)' \
	  'make up                       Build and start the Lab 4 P4/BMv2 container' \
	  'make compile                  Compile p4/switch.p4 with p4c into build/' \
	  'make deploy                   Start s1 (Thrift 9090) and s2 (Thrift 9091) topology' \
	  'make apply-cli                Apply cli/s1-base.txt, cli/s2-base.txt, and cli/s1-acl.txt' \
	  'make cli-s1 / make cli-s2     Open interactive simple_switch_CLI on s1 or s2' \
	  'make a / make b               Run Part A (P4 pipeline) / Part B (CLI control) checks' \
	  'make test                     Check release compatibility, then run all checks' \
	  'make test-offline             Run all checks without an online version check' \
	  'make status / make shell      Inspect the running lab' \
	  'make clean                    Remove only this lab container and topology'

pretest:
	@python3 -B .github/golden/pretest.py

build:
	$(COMPOSE) build

up:
	@mkdir -p build results captures
	$(COMPOSE) up -d --build
	@sh tests/wait_ready.sh

down:
	$(COMPOSE) down --remove-orphans

compile: up
	docker exec $(CONTAINER) python3 harness/lab4.py compile

deploy: up
	docker exec $(CONTAINER) python3 harness/lab4.py deploy

apply-cli: up
	docker exec $(CONTAINER) python3 harness/lab4.py apply-cli --with-acl

status:
	docker exec $(CONTAINER) python3 harness/lab4.py status --json

cli-s1:
	docker exec -it $(CONTAINER) simple_switch_CLI --thrift-port 9090

cli-s2:
	docker exec -it $(CONTAINER) simple_switch_CLI --thrift-port 9091

policy:
	@bash .github/policy/00_layout.sh
	@bash .github/policy/01_integrity.sh

check-update:
	python3 .github/release/upgrade.py check

update:
	python3 .github/release/upgrade.py update

test: check-update
	@$(MAKE) test-offline

test-offline: policy up
	@sh tests/00_env.sh
	@for group in $(GROUPS); do python3 tests/grade.py "$$group" || exit $$?; done
	@python3 tests/grade.py report
	@sh tests/80_git.sh
	@printf '\nAll Lab 4 checks passed.\n'

$(GROUPS):
	@python3 tests/grade.py $@

a:
	@for group in a1 a2; do python3 tests/grade.py "$$group" || exit $$?; done

b:
	@for group in b1 b2 b3 b4 b5; do python3 tests/grade.py "$$group" || exit $$?; done

report:
	@python3 tests/grade.py report

git:
	@sh tests/80_git.sh

shell:
	docker exec -it $(CONTAINER) bash

logs:
	$(COMPOSE) logs --no-color --tail=100
	@printf '%s\n' 'Switch logs and check evidence are also under results/ and captures/.'

clean:
	@sh tests/clean.sh
