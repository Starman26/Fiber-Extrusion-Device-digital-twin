# Experimentos de identificación y validación (MIT FrED GUI)

Los tres casos están automatizados en `apps/device/experiment_runner.py` (requiere `data_retrieval.py` en la misma
carpeta del fred-device): `python3 experiment_runner.py 1|2|3` lanza la app original, fija los valores y modos en los
tiempos indicados abajo, graba el CSV ancho en `retrieval/` con cada acción como evento, y al terminar (o si la
temperatura filtrada pasa de 150 °C) deja todo en estado seguro y descarga el CSV de la GUI con el nombre del caso.
Las tablas siguientes describen lo que hace el runner; sirven también para correrlo a mano. Anotar la temperatura
ambiente al inicio. No recalibrar el motor ni la cámara a mitad de un caso.

El ventilador se controla con el slider "Fan Duty Cycle" (30 % por defecto) y se registra en COOLING DATA y en el CSV de
data_retrieval. En los casos 1 a 3 se deja en 30 %; el caso 4 lo escalona.

Valores esperados con el ajuste preliminar sobre los datos del 2026-09-25 y 2026-10-05: K2 ≈ 1 °C/s por unidad de
duty, hA/Cth ≈ 0.002 1/s (τ ≈ 450 s). Sirven para detectar anomalías durante la corrida, no son el resultado.

## Caso 1 · Térmico en lazo abierto (ecuación 70: K2, hA/Cth, K1, τ)

Partir del hot-end a temperatura ambiente. Extrusión 0 rpm, motor DC apagado, cámara apagada.

| Paso | Heater Open Loop PWM | Duración | T filtrada esperada al final |
|---|---|---|---|
| 1 | 25 % | 5 min | ≈ 80 °C, pendiente inicial ≈ 0.25 °C/s |
| 2 | 40 % | 3 min | ≈ 125 °C |
| 3 | 0 % | 10 min | enfriamiento natural hacia ambiente |

Botones: fijar el PWM en el campo, pulsar "Start Heater Open Loop" una sola vez; cambiar el valor del campo en cada
paso sin volver a pulsar el botón. Si T filtrada pasa de 150 °C, poner 0 %.
Archivo: `exp1_heater_openloop_25_40_0.csv`.

## Caso 2 · Motor DC sin fibra (K y τ del motor, duty→rpm con y sin carga)

Calefactor apagado, extrusión 0 rpm. Sin fibra en el spooler.

| Paso | Modo | Valor | Duración |
|---|---|---|---|
| 1 | DC Motor Open Loop | PWM 20, 35, 50, 65, 80 % | 30 s cada uno |
| 2 | DC Motor Open Loop | PWM 0 % | 20 s, luego detener lazo abierto |
| 3 | Motor Close Loop, Kp 0.5 Ki 0.5 Kd 0.05 | setpoint 30 rpm | 60 s |
| 4 | Motor Close Loop | setpoint 45 rpm | 60 s |
| 5 | Motor Close Loop | setpoint 20 rpm | 60 s |

Con fibra enganchada (caso 3) el mismo setpoint de 30 rpm pidió ≈ 36 % de duty; sin fibra la calibración predice 25 %.
Esa diferencia es el par de carga. Archivo: `exp2_dc_motor_steps.csv`.

## Caso 3 · Extrusión completa en lazo cerrado (validación del modelo acoplado y del diámetro)

Cámara calibrada antes de empezar (alambre de 0.94 mm). Fibra enganchada al spooler.

| Variable | Valor |
|---|---|
| Temperatura | precalentar en lazo abierto a 40 % hasta 80 °C, 12 % durante 10 s, luego lazo cerrado 93 °C con Kp 1.5, Ki 0.01, Kd 0.05 (ver nota) |
| Extrusión | 0.2 rpm |
| Spooler, lazo cerrado | 30 rpm, Kp 0.5, Ki 0.5, Kd 0.05 |
| Diámetro objetivo | 0.35 mm |
| Cámara | "Start Camera Feed" activo |

Secuencia: al abrir, Heater Open Loop PWM 40 y "Start Heater Open Loop"; al llegar T filtrada a 80 °C poner PWM 12;
10 s después apagar el lazo abierto (mismo botón) y pulsar de inmediato "Start Temperature Close Loop". Esperar 1 min
entre 91 y 95 °C, arrancar extrusión y spooler, esperar fibra continua en cámara, y entonces:

| Paso | Spooler setpoint | Duración |
|---|---|---|
| 1 | 30 rpm | 3 min |
| 2 | 40 rpm | 2 min |
| 3 | 20 rpm | 2 min |
| 4 | 30 rpm | 2 min |

El diámetro debe bajar al subir las rpm y subir al bajarlas (conservación de masa, d ∝ 1/√v). Archivo: `exp3_extrusion_93C_02rpm.csv`.

### Nota del windup (controller.py)

El primer `dt` del PID de temperatura es el tiempo desde que arrancó el programa y entra entero a la integral. Pulsar
"Start Temperature Close Loop" a los 10 s mete ≈ 0.7 % de duty; a los 1140 s metió 85 % y la corrida se fue a 145 °C.
Los casos 1 y 2 no usan ese lazo. El lazo abierto del calefactor también actualiza el reloj del PID, así que
precalentar en lazo abierto y cambiar a lazo cerrado cerca del setpoint elimina el windup sin depender de cuándo se
pulsa el botón. Medido el 2026-10-05: Kp 1.5 / Ki 0.005 desde frío dio 100-106 °C de pico (el modelo del experimento 1,
con retardo de 20 s, predice 98-105 según el instante del botón). Simulado con ese modelo, precalentar a 40 % hasta
80 °C y cerrar el lazo con Kp 1.5, Ki 0.01, Kd 0.05 da pico 93.3 °C y estable a los 7 min. Las ganancias quedan en el CSV.

## Caso 4 · Escalones de ventilador durante extrusión estable (estructura del modelo)

Continuación del caso 3 con todo igual (93 °C lazo cerrado, extrusión 0.2 rpm, spooler 30 rpm lazo cerrado, cámara
activa, fibra continua). Empezar cuando el diámetro lleve 2 min estable.

| Cronómetro | Fan Duty Cycle |
|---|---|
| 0:00 | 30 % (línea base) |
| 2:00 | 60 % |
| 4:00 | 100 % |
| 6:00 | 15 % (si la fibra llega blanda al carrete, volver a 30 y anotarlo) |
| 8:00 | 30 % |
| 10:00 | fin, "Download CSV File" como `exp4_fan_steps_extruding` |

Qué responde: si el diámetro medio cambia con el ventilador a extrusión y spooler constantes (entonces la viscosidad
de la ecuación 68 importa y se ajusta con esto) y si la temperatura del hot-end o su duty cambian con el ventilador
(término de pérdidas dependiente del aire, no previsto en la ecuación 70). Si hay efecto térmico, añadir un caso 1b:
calefactor en lazo abierto a 25 % fijo, sin extruir, escalones de ventilador de 3 min.
