"""Teste isolado do InputFreezer, sem depender do pystray.

Execute com o app FECHADO. Ctrl+C no terminal nao funciona durante o
congelamento (o teclado esta bloqueado).
"""

import time

from input_freeze import (
    MASTER_COMBO,
    InputFreezer,
    combo_label,
    create_credential,
)

SENHA = "teste123"
COMBO_EMERGENCIA = ["ctrl", "f9"]
LIMITE_SEGUNDOS = 120


def main():

    credential = create_credential(SENHA)

    print("Mouse e teclado serao bloqueados agora.")
    print(f"Senha correta: {SENHA}")
    print(
        "Combo de emergencia do teste: "
        f"{combo_label(COMBO_EMERGENCIA)} (5s)"
    )
    print(
        "Combo mestre do modulo: "
        f"{combo_label(sorted(MASTER_COMBO))} (3s)"
    )
    print(f"Limite de seguranca do teste: {LIMITE_SEGUNDOS}s\n")

    def on_mask(count):
        print(f"  caracteres digitados: {count}")

    def on_error():
        print("  senha incorreta")

    def on_unlock(reason):
        print(f"\nLIBERADO ({reason})")

    freezer = InputFreezer(
        credential,
        emergency_combo=COMBO_EMERGENCIA,
        on_mask=on_mask,
        on_unlock=on_unlock,
        on_error=on_error,
    )

    freezer.start()

    inicio = time.time()

    while freezer.active and (time.time() - inicio) < LIMITE_SEGUNDOS:
        time.sleep(0.2)

    if freezer.active:
        freezer.stop()
        print("\nLimite do teste atingido: liberado pelo proprio teste.")

    print("Fim do teste.")


if __name__ == "__main__":
    main()