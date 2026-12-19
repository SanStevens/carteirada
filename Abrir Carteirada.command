#!/bin/bash
cd "$(dirname "$0")" || exit 1
python3 iniciar.py || read -r -p "Não foi possível abrir. Confira o erro acima e pressione Enter."
