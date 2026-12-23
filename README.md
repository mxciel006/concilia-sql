# concilia-sql

[![tests](https://github.com/mxciel006/concilia-sql/actions/workflows/tests.yml/badge.svg)](https://github.com/mxciel006/concilia-sql/actions/workflows/tests.yml)

Motor de conciliação que cruza **pedidos (CSV)**, **entregas (XML)** e
**pagamentos (PDF)** em um banco SQL e aponta o que não fecha.

> **Em desenvolvimento.** O andamento está em [PROGRESSO.md](PROGRESSO.md).

**English:** a SQL-first engine that will reconcile orders, deliveries and
payments and report every mismatch. Work in progress.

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

Coloque os arquivos em uma pasta e rode:

```powershell
.venv\Scripts\concilia-sql run PASTA
```

No Linux ou macOS, use `.venv/bin/concilia-sql`. O banco fica em
`var/concilia.db`. Repetir o comando não duplica nada: os arquivos
já importados são ignorados.

| Comando | O que faz |
|---|---|
| `run PASTA` | Importa os arquivos de uma pasta e concilia |
| `report` | Exporta as exceções em aberto para CSV e HTML, em `var/reports` |
| `web` | Abre o painel em `http://127.0.0.1:5000`, só neste computador |

O código de saída é 0 quando tudo foi processado, 1 quando algum arquivo foi
recusado e 2 quando o comando não pôde terminar.

### Formato dos arquivos

**Pedidos:** CSV em UTF-8, separado por vírgula, com uma linha por item.

```csv
order_number,ordered_on,customer_code,customer_name,sku,quantity,unit_price
PED-1,2026-01-31,CLI-1,Nome do cliente,SKU-1,2,19.90
```

**Entregas:** XML com as quantidades entregues de cada item.

```xml
<deliveries>
  <delivery code="ENT-1">
    <order_number>PED-1</order_number>
    <delivered_on>2026-02-02</delivered_on>
    <items><item sku="SKU-1" quantity="2"/></items>
  </delivery>
</deliveries>
```

**Pagamentos:** PDF com texto, um comprovante por página, com estas linhas:

```text
Código: REC-1
Pedido: PED-1
Data: 03/02/2026
Valor: R$ 39,80
```

## Dados

O repositório não contém arquivos de dados nem informação de empresas ou pessoas
reais. Os testes criam os próprios arquivos, com valores inventados.

## Licença

[MIT](LICENSE)
