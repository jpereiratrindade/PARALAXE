# Integração com SisTer/SYNTH

Paralaxe continua executando na workstation `10.163.80.176:8097`.
O portal `10.163.80.129:8877` recebe um cartão, uma rota de abertura e
registro remoto observado pelo SYNTH. A identidade usa `UNVERIFIED`:
o diagnóstico HTTP não constitui verificação criptográfica.

`GET /api/health` é público para Hosts permitidos e retorna apenas
`{"service": "paralaxe", "status": "ok"}`. Interface, projetos, arquivos e
operações continuam exigindo autenticação no modo LAN. O diagnóstico indica
servidor HTTP disponível; não certifica funcionamento do motor ODM.

`paralaxe.json` contém o registro de integração versão 0.1.0.
`prepare.py CAMINHO` adapta uma cópia do release atual do portal, incluindo
catálogo, manifesto, cartão e rota. Execute sobre uma cópia nova; o script
recusa conteúdo diferente do esperado. Use o instalador transacional do
portal para publicar o pacote, preservando seus backups e rollback.

Pacote preparado em 30/11/2026 no servidor:
`~/sister-paralaxe-integration-20261130/`.

Ativação administrativa via SSH, a partir da workstation:

```sh
ssh -t jpereiratrindade@10.163.80.129 'sudo bash ~/sister-paralaxe-integration-20261130/activate.sh'
```

O pacote inclui o binário SYNTH já compilado; não exige compilador no servidor.

Depois da ativação, confira o cartão em `http://10.163.80.129:8877/`
e a abertura por `http://10.163.80.129:8877/_sister/open/paralaxe`.
O observador atualiza disponibilidade periodicamente; o navegador solicita
usuário `paralaxe` e a senha já configurada na workstation.

Validação do pacote: 31 testes de servidor, sintaxe JavaScript, validação
do catálogo, geração do manifesto, diagnóstico desde o servidor e SHA256.
Ativação ainda depende de sudo no servidor. Se o portal receber outra
atualização antes da ativação, gere novo pacote a partir do novo release.
