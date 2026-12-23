# concilia-sql

[![tests](https://github.com/mxciel006/concilia-sql/actions/workflows/tests.yml/badge.svg)](https://github.com/mxciel006/concilia-sql/actions/workflows/tests.yml)

Cruza **pedidos (CSV)**, **entregas (XML)** e **pagamentos (PDF)** em um banco
SQL e aponta o que não fecha: item não entregue, valor divergente, pagamento
repetido.

**English:** a SQL-first engine that reconciles orders, deliveries and payments
and reports every mismatch. Python validates the files, SQLite finds the
problems, and a small web panel shows them.

## Como funciona

```mermaid
flowchart LR
  A[CSV, XML e PDF] --> B[Validar em Python]
  B -->|com erro| C[Recusar o arquivo e explicar]
  B -->|correto| D[(SQLite)]
  D --> E[Conciliar em SQL]
  E --> F[Painel, CSV e HTML]
```

Cada pedido termina como **conciliado**, **divergente** ou **pendente**, e cada
problema vira uma exceção:

| Problema | Quando aparece |
|---|---|
| Sem entrega | O pedido não tem nenhuma entrega |
| Sem pagamento | O pedido tem valor e nenhum pagamento |
| Quantidade divergente | Um item chegou a mais, a menos ou sem ter sido pedido |
| Valor divergente | O total pago difere do pedido acima da tolerância |
| Possível pagamento repetido | Mesmo pedido e mesmo valor, em poucos dias, e o pedido foi pago a mais ou não existe |
| Entrega sem pedido | A entrega cita um pedido que não existe |
| Pagamento sem pedido | O pagamento cita um pedido que não existe |

A tolerância, o prazo e a gravidade ficam em [rules.toml](config/rules.toml).
Quando o problema deixa de existir, a exceção é resolvida na execução seguinte e
continua no histórico.

## O que vale a pena ver no código

- **SQL:** a [conciliação](src/concilia_sql/sql/reconcile.sql) usa CTEs, e a
  [busca de pagamento repetido](src/concilia_sql/sql/duplicate_payments.sql) usa
  window functions.
- **Banco:** o [schema](src/concilia_sql/sql/schema.sql) tem chaves estrangeiras,
  índices parciais e uma auditoria que não aceita alteração nem exclusão.
- **Repetição sem efeito:** o mesmo arquivo, mesmo com outro nome, é reconhecido
  pelo SHA-256 e ignorado.
- **Tudo ou nada:** cada arquivo é gravado em uma
  [transação](src/concilia_sql/ingest.py). Se algo falha, nenhum registro dele
  é salvo.
- **Entrada não confiável:** o XML não pode declarar entidades, o CSV exportado
  não executa fórmulas e o painel mostra código malicioso como texto.
- **Testes:** rodam em Linux e Windows a cada mudança.

O motivo de cada escolha está em [Decisões técnicas](docs/decisions.md), e o
efeito do índice principal, em
[Como o banco executa a conciliação](docs/plano-de-execucao.md).

**Stack:** Python 3.11+, SQLite, Flask e pytest.

## Como instalar

No Windows (PowerShell):

```powershell
git clone https://github.com/mxciel006/concilia-sql.git
cd concilia-sql
python -m venv .venv
.venv\Scripts\python -m pip install -e ".[dev]"
.venv\Scripts\python -m pytest
```

No Linux ou macOS:

```bash
git clone https://github.com/mxciel006/concilia-sql.git
cd concilia-sql
python3 -m venv .venv
.venv/bin/python -m pip install -e ".[dev]"
.venv/bin/python -m pytest
```

## Como usar

Coloque os arquivos em uma pasta e rode, dentro da pasta do projeto:

```powershell
.venv\Scripts\concilia-sql run PASTA
.venv\Scripts\concilia-sql web
```

No Linux ou macOS, use `.venv/bin/concilia-sql`. O banco fica em
`var/concilia.db`.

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

## Limites

- Só lê arquivos nos três formatos acima. PDF digitalizado como imagem não é
  aceito.
- O painel é só para consulta e só abre no próprio computador.
- Um pedido já gravado não pode ser corrigido por um novo arquivo.
- Cada execução confere todos os pedidos do banco.

## Dados

O repositório não contém arquivos de dados nem informação de empresas ou pessoas
reais. Os testes criam os próprios arquivos, com valores inventados.

## Licença

[MIT](LICENSE)
