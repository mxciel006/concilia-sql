# Decisões técnicas

Cada decisão traz o motivo e, quando existe, o que se perde com ela.

## SQLite em vez de um servidor de banco

O projeto roda em um computador, com um usuário por vez. O SQLite não exige
instalação e guarda tudo em um arquivo. As tabelas são `STRICT`, para o banco
recusar um valor do tipo errado.

**Custo:** só uma gravação acontece por vez. Para vários usuários gravando
juntos, seria preciso trocar de banco e adaptar parte do SQL.

## A conciliação fica no SQL

O Python lê e valida os arquivos. Quem compara é o banco, em consultas separadas
do código, que podem ser lidas e testadas sozinhas. Os valores entram sempre como
parâmetros, nunca colados no texto da consulta.

**Custo:** a regra que decide a situação do pedido aparece em duas consultas,
`reconcile.sql` e `detect_problems.sql`. Um teste passa todas as situações pelas
duas e confere o resultado de cada uma.

## Somar antes de juntar

Um pedido com duas entregas e dois pagamentos viraria quatro linhas em um `JOIN`
direto, e os valores sairiam multiplicados. Por isso, cada lado é somado antes da
junção.

## Dinheiro em centavos

Os valores são guardados como números inteiros. Com números decimais comuns, a
soma de 0,10 e 0,20 não dá exatamente 0,30, e a diferença apareceria como erro.

## Dois tipos de repetição

- **Arquivo repetido:** o SHA-256 do conteúdo identifica o arquivo, mesmo com
  outro nome. Ele é ignorado.
- **Registro repetido:** um arquivo novo com um pedido, uma entrega ou um
  comprovante que já existe é recusado, com a lista do que se repete. Chaves
  `UNIQUE` garantem isso no banco.

**Custo:** corrigir um pedido já gravado não é possível por arquivo.

## Um erro recusa o arquivo inteiro

Gravar só as linhas corretas deixaria pedidos pela metade, e a conciliação
apontaria divergências falsas. A recusa mostra os problemas do arquivo de uma
vez, para a pessoa corrigir tudo antes de reenviar.

**Custo:** uma linha errada segura as outras até a correção.

## Entrega e pagamento não exigem um pedido

O número do pedido não é chave estrangeira nessas duas tabelas. Os arquivos podem
chegar em qualquer ordem, e uma entrega sem pedido é um problema a mostrar, não
um dado a recusar. As outras relações usam chave estrangeira.

## Parcela não é pagamento repetido

Dois pagamentos iguais e próximos podem ser parcelas. O alerta só aparece quando
o total pago passa do valor do pedido ou quando o pedido não existe.

**Custo:** se um pedido de duas parcelas iguais recebe a primeira em dobro e a
segunda nunca chega, a conta fecha e nada é apontado.

## Exceções têm começo e fim

Cada problema aberto tem uma só linha, garantida por um índice único parcial.
Quando deixa de existir, recebe a data de resolução. Se voltar, abre uma nova
linha, e o histórico mostra que ele se repetiu.

## A falha também é registrada

O registro de sucesso é gravado na mesma transação dos dados. O de falha é
gravado depois que ela é desfeita, porque sumiria junto. Gatilhos no banco
impedem alterar ou excluir a auditoria.

**Custo:** quem tem acesso ao arquivo do banco ainda pode remover os gatilhos.

## Arquivos de entrada não são confiáveis

- **XML:** declarações de entidades são recusadas, o que evita arquivos feitos
  para esgotar a memória ou ler outros arquivos do computador.
- **CSV exportado:** um texto que começa como fórmula é neutralizado antes de
  chegar ao Excel.
- **Painel:** os textos são escapados, e uma política de segurança só permite
  arquivos do próprio painel. O banco é aberto apenas para leitura.

## O painel só atende o próprio computador

Ele não tem login. Por isso, só aceita conexões locais e recusa outros nomes de
endereço, o que impede um site de alcançá-lo pelo navegador.

**Custo:** para uso em rede, faltariam login, HTTPS e um servidor próprio para
isso.
