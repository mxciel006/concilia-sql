# concilia-sql

[![tests](https://github.com/mxciel006/concilia-sql/actions/workflows/tests.yml/badge.svg)](https://github.com/mxciel006/concilia-sql/actions/workflows/tests.yml)

Motor de conciliação que cruza **pedidos (CSV)**, **entregas (XML)** e
**pagamentos (PDF)** em um banco SQL e aponta o que não fecha.

> **Em desenvolvimento.** O andamento está em [PROGRESSO.md](PROGRESSO.md).

**English:** a SQL-first engine that will reconcile orders, deliveries and
payments and report every mismatch. Work in progress, synthetic data only.

## O problema

Pedido, entrega e pagamento costumam vir de fontes diferentes. Conferir tudo à
mão é lento e deixa passar item não entregue, valor divergente e pagamento
repetido.

## O que o projeto vai fazer

- Validar cada arquivo e recusar os quebrados com um erro claro
- Ignorar arquivo repetido, comparando o hash SHA-256
- Impedir registro duplicado com chaves `UNIQUE` no banco
- Conciliar em SQL, com CTEs e window functions
- Ler as regras de um arquivo TOML, sem mudar o código
- Registrar cada etapa em uma trilha de auditoria
- Mostrar as exceções em um painel e em relatórios

## Stack

Python 3.11+, SQLite, SQL puro parametrizado, Flask e pytest.

## Como rodar

No Windows (PowerShell):

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -e ".[dev]"
.venv\Scripts\python -m pytest
```

No Linux ou macOS:

```bash
python3 -m venv .venv
.venv/bin/python -m pip install -e ".[dev]"
.venv/bin/python -m pytest
```

## Dados

Todos os dados são fictícios e gerados por código. O repositório não contém
informação de empresas ou pessoas reais.

## Licença

[MIT](LICENSE)
