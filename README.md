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

## Como usar

Este comando gera arquivos fictícios, importa os três e concilia:

```powershell
.venv\Scripts\concilia-sql demo
```

No Linux ou macOS, use `.venv/bin/concilia-sql`. Os arquivos ficam em `var/demo`
e o banco em `var/concilia.db`. Repetir o comando não duplica nada: os arquivos
já importados são ignorados.

| Comando | O que faz |
|---|---|
| `demo` | Gera arquivos fictícios, importa e concilia |
| `generate PASTA` | Só gera os arquivos fictícios |
| `run PASTA` | Importa os arquivos de uma pasta e concilia |
| `report` | Exporta as exceções em aberto para CSV e HTML, em `var/reports` |
| `web` | Abre o painel em `http://127.0.0.1:5000`, só neste computador |

Os números dos pedidos se repetem entre sementes. Para testar outra, use também
outro banco: `demo --seed 8 --db var/outro.db`.

O código de saída é 0 quando tudo foi processado, 1 quando algum arquivo foi
recusado e 2 quando o comando não pôde terminar.

## Dados

Todos os dados são fictícios e gerados por código. O repositório não contém
informação de empresas ou pessoas reais.

## Licença

[MIT](LICENSE)
