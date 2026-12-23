# Como o banco executa a conciliação

O comando `EXPLAIN QUERY PLAN` mostra como o SQLite pretende executar uma
consulta. `SEARCH` vai direto às linhas certas por um índice; `SCAN` percorre a
tabela inteira.

## O que foi medido

A consulta [`reconcile.sql`](../src/concilia_sql/sql/reconcile.sql) rodou com
pedidos criados só para a medição, em um banco em memória (SQLite 3.53.1), com e sem o índice
`ix_deliveries_order_number`.

| Pedidos | Com o índice | Sem o índice |
|---:|---:|---:|
| 5.000 | 0,04 s | 1,2 s |
| 20.000 | 0,19 s | 18,3 s |

Com 4 vezes mais pedidos, o tempo cresce cerca de 4 vezes com o índice e cerca
de 15 vezes sem ele. Os segundos mudam de um computador para outro; a diferença
de ritmo é o que importa.

## Por que o índice faz diferença

Para cada pedido, a consulta pergunta se existe alguma entrega. Este é o trecho
do plano que responde a essa pergunta:

```text
com o índice:  SEARCH d USING COVERING INDEX ix_deliveries_order_number (order_number=?)
sem o índice:  SCAN d
```

Sem o índice, o banco percorre as entregas do começo a cada pedido.

## O que o plano mostra nas outras partes

- **Pagamentos:** a soma por pedido lê só o índice `ix_payments_order_number`,
  que já traz o valor e está na ordem certa.
- **Pagamento repetido:** o mesmo índice entrega as linhas para a window
  function em ordem de pedido, valor e data.
- **Tempo de pendência:** a consulta lê só as exceções abertas, pelo índice
  parcial `ux_exceptions_open`.

## Limites conhecidos

- A conciliação percorre todos os pedidos a cada execução. Isso é aceitável para
  este volume; com milhões de pedidos, valeria conciliar só os que mudaram.
- O ranking de problemas percorre todas as exceções, porque também conta as já
  resolvidas.

Os testes conferem que as consultas continuam usando esses três índices.
