# orion-bridge-fred3

Plugin de ORION Bridge (protocolo Saiph) para la **FrED 3.0**, la máquina de extrusión de fibra con GUI en
Raspberry Pi y lazos de control en un ESP32. Expone la máquina a un agente de IA mediante una capability card.

- `device_type`: **`fred3`** (no choca con el plugin `fred` de la FrED antigua, que habla ASCII por serial).
- Transporte: el "twin link" de `fred3-device-mod` (TCP, puerto 5555, un objeto JSON por línea).
- Dependencias: solo la biblioteca estándar de Python (>= 3.9) y `orion-bridge >= 3.3`.
- Probado con orion-bridge 3.11.0 y 3.13.0; las versiones 0.2.0 a 0.5.0, con 3.14.x.

## Qué puede y qué no puede hacer el agente

El alcance lo decide la máquina, no el plugin:

| Puede | No puede |
|---|---|
| Leer la telemetría de la sesión (10 Hz) | Arrancar el PWM de lazo abierto o el lazo de diámetro |
| Arrancar y parar 4 lazos: temperatura, bobinador, extrusor, ventiladores (desde 0.3.0) | Arrancar el extrusor con la boquilla fría |
| Cambiar 5 setpoints | Cambiar ganancias PID, PWM de lazo abierto o modos |
| Etiquetar la fase de la fibra | Encender un permiso que una persona apagó en la máquina |
| Encender y apagar los dos permisos (desde 0.2.0) | Elegir qué programa se arranca o con qué argumentos |
| Inyectar **una** falla física acotada a la vez | Mantener una falla más de 300 s |
| Correr un experimento de falla completo (desde 0.2.0) | |
| Abrir y cerrar el programa de la máquina (desde 0.2.0) | |
| Pedir un paro (`emergency_stop`) | |

Los permisos son dos botones en la ventana de la FrED, **apagados en cada arranque**: *Allow teleop / twin control*
(setpoints) y *Allow fault injection* (fallas). Desde 0.2.0 el agente puede encenderlos con `set_permissions`, y la
persona en la máquina manda: si apaga un botón a mano, el agente ya no puede encenderlo (`operator_locked`) hasta que
ella lo encienda de nuevo. Con `TWIN_REMOTE_PERMIT=0` en la Pi los botones vuelven a ser solo locales. Además la Pi
solo obedece a las IP de `TWIN_CONTROL_FROM`. Si la máquina rechaza algo, el agente recibe un **error** con el motivo
literal de la máquina, nunca un éxito.

**Desde 0.3.0 el agente puede poner la máquina a trabajar** (`start_loops`). Eso calienta una boquilla real y mueve
motores reales, sin que haga falta una persona al lado. Las reglas que lo acotan están en la sección
[Arrancar y parar lazos](#arrancar-y-parar-lazos); con `TWIN_REMOTE_LOOPS=0` en la Pi vuelve a ser solo local.

## Instalación

Desde 0.5.0 el plugin vive en el repositorio del twin, en `apps/fred3/orion-plugin` (antes `results/plugins` y zips
sueltos). En la Pi lo instala y actualiza `fred update` (`apps/fred3/tools/update_pi.sh`) junto con la GUI, y `fred`
arranca la GUI y el bridge juntos (`apps/fred3/README.md`, "Update on the Pi"); lo de abajo es para hacerlo a mano.

Cargar el `.zip` desde el Plugin Tester del bridge (no se instala nada con pip), o en modo desarrollo:

```sh
pip install -e .
orion handlers        # debe listar fred3 / Fred3Handler
```

El `.zip` debe tener la carpeta `orion-bridge-fred3/` en la raíz, con `pyproject.toml` dentro.

### Instalar o actualizar en la Pi, y arrancar el bridge

Con el bridge detenido. El primer comando instala en el mismo Python que usa `orion` (pipx, venv u otro), sin tocar
ningún otro paquete; desde la copia del repositorio (o un zip en `~/Downloads`):

```bash
PY=$(head -1 "$(which orion)" | sed 's/^#!//'); $PY -m pip install --no-deps --force-reinstall ~/fred-twin/apps/fred3/orion-plugin
```

```bash
orion handlers                  # debe listar fred3
```

```bash
orion login                     # solo la primera vez
```

```bash
orion --start                   # arranca el bridge en esta terminal; Ctrl+C lo detiene
```

Otras formas: `orion` abre la ventana (ahí se añade el dispositivo y se pulsa Connect), `orion --list` muestra los
perfiles guardados y `orion -c NOMBRE --start` arranca uno en concreto. La GUI de la FrED tiene que estar abierta.

## Configuración

```toml
[[devices]]
type = "fred3"
id   = "fred3-lab"
host = "192.168.137.50"   # IP de la Raspberry Pi, o "mock"
port = 5555               # opcional
```

| Campo | Por defecto | Uso |
|---|---|---|
| `host` | (obligatorio) | IP de la Pi, o `mock` para el simulador integrado |
| `port` | 5555 | Puerto del twin link |
| `connect_timeout_s` | 5.0 | Tope de `connect()`; no bloquea el arranque del bridge |
| `history_s` | 600 | Ventana de historial que guarda el plugin |
| `gui_command` | (vacío) | Comando que arranca el programa de la FrED, por ejemplo `/home/pi/fred-venv/bin/python main.py`. Vacío: el bridge no lo maneja |
| `gui_cwd` | (vacío) | Carpeta desde la que se corre ese comando |
| `mock_time_scale` | 1.0 | Solo mock: acelera la planta de juguete |
| `mock_control_enabled` / `mock_faults_enabled` | true | Solo mock: las dos casillas del operador |
| `mock_legacy_server` | false | Solo mock: imita la GUI antigua (sin `stop` ni `status`) |
| `video_fps` | 5 | Cuadros de cámara por segundo que viajan con las filas en vivo mientras la cámara de la FrED corre; 0 = solo filas |

En la Pi, la IP del PC que corre el bridge debe estar en `TWIN_CONTROL_FROM`.

Si la GUI de la FrED no está abierta cuando arranca el bridge, `connect()` falla en pocos segundos con un mensaje
claro, pero el plugin sigue reintentando en segundo plano y el dispositivo queda disponible solo cuando la GUI arranca.
Si el enlace se cae, se reconecta solo.

### Arrancar el programa desde el bridge (`gui_command`)

Solo sirve cuando **el bridge corre en la misma computadora que la GUI** (la Raspberry Pi), con `host = "127.0.0.1"`:

```toml
[[devices]]
type        = "fred3"
id          = "fred3-lab"
host        = "127.0.0.1"
gui_command = "/home/pi/fred-venv/bin/python main.py"
gui_cwd     = "/home/pi/Desktop/fred/fred3_gui_twin"
```

Con `gui_command` puesto, el dispositivo aparece conectado aunque la GUI esté cerrada, para que el agente pueda pedir
`launch_gui`; mientras tanto `get_status` responde `machine_link: down` y las demás acciones dan `link_down`.

- El comando sale **solo** de esta configuración. Ninguna acción acepta un comando, una ruta ni argumentos, y no se
  usa shell.
- La GUI se arranca separada del bridge: sigue abierta si el bridge se reinicia. Por eso `close_gui` solo cierra una
  GUI que este mismo proceso del bridge arrancó.
- Si el bridge no tiene pantalla (servicio, SSH), el plugin apunta la GUI a la sesión de escritorio del mismo usuario
  (`WAYLAND_DISPLAY` o `DISPLAY=:0`). Lo que la GUI imprime va a `~/.orion/logs/fred3_gui_<id>.log`, y si no arranca el
  agente recibe el final de ese archivo.

## Acciones

| Acción | Parámetros | Notas |
|---|---|---|
| `get_status` | — | Última fila condensada (unidades en los nombres), edad del dato, lazos activos, falla, fase, permisos. Solo lectura |
| `get_history` | `seconds` (30; 1-600), `max_points` (60; 2-200), `fields` (máx. 16) | Series por columnas, submuestreadas, más los eventos de la máquina. Solo lectura |
| `get_machine_info` | `include_columns` (false) | Metadatos de la sesión, estado del enlace, límites. Solo lectura |
| `set_setpoints` | `target_temperature_C` 0-130, `extrusion_motor_rpm` 0-10, `motor_setpoint_rpm` 0-60, `fan_duty_pct` 0-100, `target_diameter_mm` 0-10 | Parcial. Fuera de rango se **rechaza**, no se recorta. Devuelve lo que la máquina aplicó |
| `wait_for_temperature` | `target_C`, `tolerance_C` (2), `timeout_s` (120; máx. 300), `hold_s` (0) | Devuelve `reached` true/false; el timeout no es un error. Solo lectura |
| `set_phase` | `phase`, `note` | `waiting`, `extrusion_ok`, `fiber_broke`, `insufficient_material`, `other` |
| `list_faults` | — | Catálogo y reglas (y la falla activa, si `hidden_fields` no la oculta). Solo lectura |
| `inject_fault` | `fault`, `max_s` (60; 5-300) | Una a la vez. El plugin mantiene el heartbeat |
| `clear_fault` | — | Termina la falla activa (y el escenario que esté corriendo) |
| `start_loops` | `loops` (lista: `temperature`, `spooler`, `extruder`, `fans`), `max_s` (1800; 30-7200) | Play a distancia, con los setpoints que la máquina tenga. Todo o nada. Necesita el permiso de teleop |
| `stop_loops` | `loops` (por defecto extrusor, bobinador y temperatura; los ventiladores siguen) | Stop lazo por lazo. No necesita permiso |
| `set_permissions` | `teleop`, `fault_injection` (true/false) | Enciende o apaga los dos botones; se mueven en la pantalla de la máquina y queda en el registro. Todo o nada |
| `start_fault_scenario` | `fault`, `fault_s` (60; 5-300), `baseline_s` (15; 0-120), `recovery_s` (20; 0-120), `enable_permission` (true) | Corre en segundo plano: línea base, falla, limpieza, recuperación. Responde de inmediato |
| `fault_scenario_status` | — | Avance o resultado: estado, paso, segundos restantes, las tres ventanas y el cambio contra la línea base. Solo lectura |
| `stop_fault_scenario` | — | Aborta el escenario y limpia la falla |
| `launch_gui` | `wait_s` (40; 5-90) | Arranca el programa configurado en `gui_command` y espera al enlace |
| `close_gui` | `force` (false) | Cierra el programa que arrancó este bridge. Se niega si hay lazos corriendo, salvo `force` |
| `emergency_stop` | — | Ver abajo |

Los rangos de los setpoints son los de los spin boxes de la GUI (`EduFrED_V3.0_GUI/generated/ui_fred.py`). La máquina
redondea la temperatura y el ventilador a enteros y el resto a 0.01; la respuesta trae `machine_adjusted` cuando lo
aplicado difiere de lo pedido. Un setpoint solo actúa si su lazo está corriendo: si no, la respuesta lleva un aviso.

Fallas disponibles: `heater_degraded`, `thermistor_drift`, `feed_slip`, `bearing_wear`, `encoder_missed`,
`fan_degraded`, `camera_bias`, `camera_dropout`, y desde 0.5.2 las de la biblioteca F1-F10: `spool_friction`,
`encoder_fault`, `supply_sag`, `heater_power_loss`, `feed_surging`, `feeder_slip`, `camera_degraded`, `camera_wobble`,
`fan_failure` (`spool_friction` y `feed_surging` necesitan el firmware `_twin` del ESP32). Una falla termina cuando pasa `max_s`, con `clear_fault` o
`emergency_stop`, si el operador desmarca la casilla, si el bridge pierde la conexión o si la temperatura real supera
160 °C. El plugin envía `{"ping": 1}` cada 2 s (la máquina borra la falla tras 6 s sin heartbeat) y **nunca** reinyecta
una falla después de reconectar. Con `hidden_fields=ig`, `get_status` muestra por qué terminó la última (`last_fault_ended`).

### Arrancar y parar lazos

`start_loops` hace lo mismo que pulsar play en la pantalla: usa los mismos métodos de la GUI, con los valores que
tenga la GUI en ese momento. Secuencia normal de un agente:

1. `set_permissions` con `teleop: true`.
2. `set_setpoints` (temperatura, rpm, ventilador).
3. `start_loops` con `["fans", "temperature"]`.
4. `wait_for_temperature`.
5. `start_loops` con `["spooler", "extruder"]`.
6. Al terminar, `stop_loops`, y los ventiladores encendidos hasta que enfríe.

Reglas, todas aplicadas **en la máquina** (la GUI), no en el plugin:

| Regla | Código de error |
|---|---|
| Solo cuatro lazos: temperatura en lazo cerrado, bobinador en lazo cerrado, extrusor y ventiladores. El PWM de lazo abierto, el lazo de diámetro, los modos y las ganancias siguen siendo de la persona en la máquina | `invalid_params` |
| Arrancar necesita el permiso de teleop; parar no necesita nada | `teleop_disabled` |
| El extrusor no arranca si el lazo de temperatura no está corriendo, ni con la boquilla a más de 10 °C por debajo del setpoint (`TWIN_EXTRUDE_MARGIN_C`) | `nozzle_cold` |
| Un lazo que el operador tiene en lazo abierto se rechaza; no se le cambia el modo | `operator_mode_conflict` |
| Si la máquina no está lista (ESP32 o cámara) no arranca nada, y no se abre ningún cuadro de diálogo en la pantalla | `machine_not_ready` |
| Todo o nada: si una condición falla, no se mueve ningún lazo de la petición | |
| **Hombre muerto:** lo que arrancó el agente se para solo al pasar `max_s` (30 min por defecto, 2 h máximo) si no vuelve a llamar `start_loops`. Los ventiladores no se paran. Lo que arrancó el operador a mano no se toca | |
| `TWIN_REMOTE_LOOPS=0` en la Pi lo apaga | `remote_loops_disabled` |

`get_status` → `permissions` muestra `can_start_loops_remotely`, `loops_started_remotely` y `remote_stop_in_s`.

Lo que estas reglas **no** cubren: el hombre muerto vive en la GUI, así que si la GUI se cuelga o se cierra mal no
actúa (el ESP32 conserva lo último que recibió; al cerrar bien la GUI sí manda STOP_ALL). El lazo cerrado de
temperatura tiene tope de setpoint (130 °C) y de duty en el firmware, pero nadie vigila humo, un atasco o una fibra
enredada: eso lo ve una persona o una cámara, no este plugin.

### Escenario de falla

`start_fault_scenario` hace en una sola petición lo que antes tomaba una docena: registra la línea base, inyecta la
falla, la sostiene, la limpia y registra la recuperación. El resultado (`fault_scenario_status`) trae, para cada
ventana, media, mínimo y máximo de temperatura, duties, velocidades y diámetros, y la diferencia de la falla y de la
recuperación contra la línea base.

- Uno a la vez. `stop_fault_scenario`, `clear_fault` y `emergency_stop` lo terminan, y la falla se limpia siempre.
- Si el permiso de fallas estaba apagado lo enciende para la corrida y lo apaga al final; si ya estaba encendido lo
  deja como estaba.
- Si la máquina termina la falla antes (el operador apaga el botón, sobretemperatura), el estado es `ended_early`.
- Con todos los lazos parados avisa que no se verá nada: la falla se inyecta, pero no hay proceso que alterar.

### `emergency_stop`

Envía `{"stop": true}`. Con la GUI nueva, la máquina para todos los actuadores y borra las fallas, incluso con el
teleop apagado; el resultado trae `stopped: true`.

Con la GUI antigua (que ignora `stop`), tras 2 s sin respuesta el plugin hace lo único que el protocolo permite: borra
la falla y pone a cero temperatura, extrusor y bobinador, uno por uno. El resultado es un **error** con
`stopped: false`, `error_code: stop_not_performed` y el texto `ACTUATORS WERE NOT STOPPED`: los lazos siguen corriendo
y el operador tiene que pulsar stop en la máquina. El ventilador no se toca a propósito.

### Códigos de error

`teleop_disabled`, `fault_injection_disabled`, `operator_locked`, `remote_permit_disabled`, `scenario_running`,
`nozzle_cold`, `machine_not_ready`, `operator_mode_conflict`, `remote_loops_disabled`,
`launch_failed`, `not_configured`, `not_started_by_bridge`, `loops_running`, `host_not_allowed`, `blocked_by_diameter_loop`,
`unsupported_by_machine`, `refused_by_machine`, `out_of_range`, `invalid_params`, `fault_already_active`,
`machine_timeout`, `link_down`, `no_telemetry`, `protocol_error`, `stop_not_performed`.

## Qué no ve el agente: la galga láser y el estado de falla (desde 0.4.1)

La Keyence IG-028 es la **verdad oculta** de los experimentos de información: el agente puede ver la cámara, el twin
o ambos, nunca la galga. Por eso el dispositivo retira por defecto todo campo de la galga de todas sus respuestas:
`diameter_ig_mm`, `ig_age_s`, `ig_connected` en `get_status`, `get_history` (pedirlos devuelve `unknown_fields` y
nulos, como un campo que no existe) y la telemetría; las columnas `ig_*` en la lista de columnas de
`get_machine_info`; los resultados del escenario de falla; y la card (`status_fields`, notas). `privacy.py` filtra por
nombre en todos los niveles de la respuesta.

Desde 0.4.2 también se oculta por defecto **el estado de falla de la máquina** (preset `fault`): en los experimentos el
operador inyecta la falla y el agente debe diagnosticarla a partir de las mediciones, así que la vista de la máquina nunca
la nombra. Desaparecen `fault` y `last_fault_ended` de `get_status`, el `fault` de la telemetría y de `wait_for_temperature`,
los eventos `fault_on` / `fault_off` de `get_history`, `active_on_machine` de `list_faults`, y las columnas `*_true`
(`temperature_true_C`, `spooler_rpm_true`, la lectura sin alterar que delata `thermistor_drift` y `encoder_missed`).
`fault_held_by_bridge` y `fault_scenario` siguen en `get_status`, sin el nombre. Lo que el agente inyecta él mismo sí se
le responde por nombre (`inject_fault`, `start_fault_scenario`, `fault_scenario_status`): fue su petición. La card deja
de prometer `fault` y `last_fault_ended` y dice que el dispositivo no reporta el estado de falla. Ojo: `clear_fault`
sigue disponible; un agente podría "curar" la falla sin diagnosticarla.

Configuración `hidden_fields`: `ig, fault` por defecto; `ig` solo, `fault` solo, una lista de patrones glob separados por
comas (`ig, fault, temperature_raw_C, cam_*`), o vacío para no ocultar nada. `get_machine_info` reporta qué se oculta.

Lo que **no** se filtra: la transmisión de filas en vivo (sección siguiente). Esa va al twin del investigador, que
oculta la galga de su lado (plugin `fred3_twin`) y la necesita para validar.

## Filas en vivo para un twin en otra computadora (desde 0.4.0)

`get_status` viaja por el canal de órdenes: una petición por lectura, unas pocas por segundo. Un gemelo digital
que corre junto a la máquina desde otra computadora necesita **cada fila a 10 Hz**, tal como se registra. Para eso
el plugin publica las filas por un canal propio, el mismo relevo que usa el video de las webcams:

1. El lector llama `POST /api/devices/{id}/rows` en ORION (`{"rate_hz": 10}` opcional; máximo 10, el muestreo de la
   máquina). Necesita sesión y poder ver el dispositivo.
2. El servidor manda a este plugin, por el socket ya autenticado del dispositivo, la acción interna
   `_stream_start {kind: "rows", url, stream_id, token, rate_hz, ...}`. No está en la card: un agente no puede
   iniciarla por `POST /actions` ni elegir a dónde van los datos.
3. El plugin abre un WebSocket a `url` (solo servidores ORION conocidos, esta computadora, o los hosts de
   `stream_hosts`, siempre `wss://` fuera de localhost) y manda **un objeto JSON por mensaje**, con la forma del
   propio enlace de la máquina: `{"meta": {...}, "stamp": ...}` una vez por sesión y primero, luego
   `{"row": {...}}` por muestra. Si se pide menos de 10 Hz, las filas se ralean; a 10 Hz van todas.
4. El lector abre `ws_url` y manda `{"token", "stream_id"}`; recibe los mismos mensajes. El servidor guarda las
   últimas 100 filas para un lector que se traba un momento y nada en disco. Al irse el último lector, el servidor
   manda `_stream_stop` y la transmisión termina.

Si el relevo va lento, el plugin tira la fila más vieja en espera (cola de 50) y la cuenta en `dropped`; nunca
frena al enlace con la máquina. `get_machine_info` reporta `live_rows` (filas, filas/s, kbps, `dropped`) mientras
hay transmisión. Medido en local: 10 filas/s, ~2.5 kB por fila, sin huecos en 15 s.

Lector de referencia: `twin/saiph.py` del Digital Twin Modeler (`dtm shadow --saiph fred3-lab-1`), copiado también en
`results/saiph_viewer/saiph_rows.py`. Sin el backend de ORION redesplegado con `/api/devices/{id}/rows`, el lector
avisa y reintenta; nada más cambia.

Configuración nueva: `stream_hosts` (opcional), hosts extra separados por comas que pueden recibir las filas.

### Cámara en el mismo canal (desde 0.5.0)

Mientras hay transmisión de filas y `video_fps` > 0, el plugin le pide a la máquina video (`{"video": true}` en el
enlace; la GUI lo atiende con `twin/frame_stream.py`) y reenvía cada cuadro como **mensaje binario** en el mismo
WebSocket: un JPEG reducido (640 px, calidad 70 por defecto en la Pi) con un segmento COM justo después del marcador
SOI que lleva `fred3:{"cam", "n", "t_s", "t_epoch", "w", "h"}`, en el reloj de las filas. Los visores de imágenes
ignoran ese segmento; `streaming.split_meta` lo lee. `cam` es `microscope` (la cámara que mide) o `webcam` (la webcam
de vista general, `twin/webcam.py`, desde 0.5.1); cada cámara va a `video_fps` y solo espera su cuadro más nuevo: un
cuadro nunca retrasa una fila. `get_machine_info` lista en `cameras` las que transmiten.

Sin cámara (no está conectada o "Start Camera Feed" está apagado) no llega ningún cuadro y `get_machine_info`
muestra `camera: false`; las filas siguen igual, como con la galga IG. Una GUI anterior ignora el pedido de video.
El relevo de ORION ya acepta binario y texto en el mismo canal (`/ws/live/publish`, tope 400 kB por cuadro): no
hace falta redesplegar el backend.

## Modo mock

`host = "mock"` levanta un servidor TCP en `127.0.0.1` que habla el mismo protocolo, así el plugin usa exactamente el
mismo código que contra la Pi. El protocolo (respuestas, textos de rechazo, redondeos, una falla a la vez, heartbeat)
sigue a `fred3-device-mod`. **La planta es de juguete**: solo se mueve en la dirección correcta, no sirve para sacar
conclusiones físicas. Diferencias con la máquina real: las casillas del operador son opciones de configuración, todos
los lazos arrancan ya corriendo, y tras un `stop` quedan parados (igual que en la real, el remoto no puede rearrancarlos).

## Pruebas

```sh
python -m pytest
```

No requieren hardware: `tests/test_mock.py` usa el mock integrado y `tests/test_tcp.py` un servidor TCP falso
(`tests/fake_twin_server.py`, escrito aparte a partir de `twin_link.py`, `twin_control.py` y `twin_faults.py`) que
cubre rechazos, heartbeat durante una falla, reconexión y la GUI antigua sin `stop`/`status`.

Para probar contra el árbol del repo del bridge en vez del instalado (PowerShell):

```powershell
$env:PYTHONPATH='D:\Escritorio\Products\FINAL_PRODUCTS\orion-bridge'; python -m pytest
```

## Estructura

| Archivo | Contenido |
|---|---|
| `orion_bridge_fred3/handler.py` | Capability card, validación y acciones |
| `orion_bridge_fred3/link.py` | Cliente TCP: hilo lector, historial, peticiones por `id`, heartbeat, reconexión |
| `orion_bridge_fred3/protocol.py` | Límites, fallas, fases y columnas (sin E/S) |
| `orion_bridge_fred3/mock.py` | Simulador integrado |
| `orion_bridge_fred3/launcher.py` | Arranca y cierra el programa de la máquina (solo el comando configurado) |
| `orion_bridge_fred3/scenario.py` | El experimento de falla: pasos, ventanas y comparación |
| `orion_bridge_fred3/streaming.py` | Filas en vivo hacia el relevo de ORION (`_stream_start` / `_stream_stop`, desde 0.4.0) |
| `orion_bridge_fred3/privacy.py` | Lo que el agente no ve (`hidden_fields`: galga IG desde 0.4.1, estado de falla desde 0.4.2) |

## Pendiente de verificar en la máquina real

- **Cámara en vivo (0.5.0).** Probado con la cámara de juguete del simulador (`tests/test_streaming.py`) y con el
  `TwinLink` + `FrameStream` reales de la GUI (`apps/fred3/python/twin`, sin Qt, imagen sintética); falta la GUI
  completa con la cámara real en la Pi y medir el ancho de banda por Cloud Run (~5 cuadros/s de ~30-50 kB).

- **Filas en vivo (0.4.0).** Probado en esta PC contra el código real del relevo de ORION y el simulador del plugin
  (`tests/test_streaming.py`, 17 pruebas, y una prueba de punta a punta con `dtm shadow --saiph`). Falta: el
  backend de ORION desplegado con `/api/devices/{id}/rows`, el plugin cargado en la Pi, y medir el retraso por
  Cloud Run con la máquina real.
- **Todo lo de 0.3.0 (`start_loops`, `stop_loops`).** Probado contra el código real de `twin/control.py` con una
  página simulada que imita los botones de play, y contra el simulador del plugin. Nunca ha arrancado un lazo en
  la máquina real: la primera vez, con una persona al lado y la mano en el stop.
- **Todo lo de 0.2.0.** `set_permissions` se probó contra el código real de la GUI (`twin/control.py`, `twin/link.py`)
  con botones simulados, no con la ventana real ni en la Pi. `launch_gui` se probó en Windows con un programa de
  prueba; falta en la Pi, en especial que la GUI abra en la pantalla cuando el bridge no se lanzó desde el escritorio.
- La GUI de la Pi tiene que ser la de `fred3_gui_twin` de esta misma fecha; una anterior ignora `permit` y
  `set_permissions` responde `unsupported_by_machine`.

- Los mensajes `stop` y `status` se implementaron según su especificación; la GUI que los responde todavía no existía
  al escribir el plugin.
- Los rangos vienen del código fuente de la GUI 3.0; si el `.deb` instalado en la Pi tiene otros, la máquina recorta y
  `machine_adjusted` lo muestra.
