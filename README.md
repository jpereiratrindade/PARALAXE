# Paralaxe

Aplicação Python independente para preparação de imagens e fotogrametria.
O motor OpenDroneMap é consumido por container; seu código-fonte não faz
parte deste projeto. Interface e documentação detalhada: [gui/README.md](gui/README.md).

## Executar

Python 3.10+, Podman e imagem ODM local. A imagem padrão está fixada pelo
SHA256 validado nesta máquina, sem download automático. Para obter a imagem:

```sh
podman pull docker.io/opendronemap/odm@sha256:6d142bccba56768c31d8805cf9927eef3c3130701623d3259e1951541469b084
python3 run.py --engine podman --datasets /caminho/dos/levantamentos
```

Acesso local: http://127.0.0.1:8097. Sem --datasets, selecione a pasta na interface.
Dados permanecem fora do repositório. As opções de rede e autenticação continuam
em `python3 run.py --help`. Motor nativo é opcional e exige --odm-root CAMINHO
ou PARALAXE_ODM_ROOT, sem dependência da localização deste projeto.

A biblioteca padrão inicia o servidor. Recursos locais de prévias usam Pillow;
análise/extração nativas usam OpenCV e NumPy; prévias GeoTIFF usam GDAL quando
disponível. O modo Podman reutiliza ferramentas da imagem para análise e
extração, dispensando instalar o ODM no Python do servidor.

## Integração com o ODM

Parâmetros: https://docs.opendronemap.org/arguments/ . O contrato é composto
por argumentos CLI, pastas montadas, logs e produtos. Documentação de opções
deve corresponder à versão da imagem. A implementação ainda concentra parte
do adaptador em gui/server.py. gui/odm_compat.py é uma exceção opcional: acessa
internos do motor para contornar a falha de texturização e requer validação
por versão. Isolar o repositório não elimina essa dependência interna.

## Validar

```sh
python3 -m unittest discover -s gui -t .
python3 -m gui.test_dji_browser
```

Alguns testes requerem bibliotecas opcionais, Firefox, ffmpeg ou Podman.
Licença: [AGPL v3](LICENSE). Proveniência: [ORIGIN.md](ORIGIN.md).
