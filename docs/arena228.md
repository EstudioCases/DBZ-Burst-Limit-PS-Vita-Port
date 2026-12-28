# Arena 228 · Batalla online en PS Vita

[Español](#español) · [English](#english) · [Ficha de Burst Limit](https://estudiocases-trofeos.laboleradelgaming.workers.dev/#/trofeos/burst-limit-vita)

## Español

**¿Necesito una cuenta para jugar?** Solo para **Versus → Batalla online** y para enviar el progreso a EstudioCases Network. La historia, los modos locales, los trofeos guardados en la Vita y Ad Hoc siguen funcionando sin cuenta.

**¿Cómo escribo la contraseña?** Toca el campo o selecciónalo con **X**. Se abre un teclado dentro del juego. Toca las letras o muévete con la cruceta y pulsa **X**. **L** cambia las mayúsculas y **R** alterna entre letras, símbolos y acentos. **Cuadrado** borra un carácter, **Triángulo** acepta el campo y **Círculo** descarta la edición. También puedes tocar los botones de la pantalla.

**Teclado Vita** es opcional y permite usar otros alfabetos cuando el sistema lo admite. Si el diálogo de la consola falla, puedes seguir escribiendo con el teclado integrado. La contraseña y la clave de recuperación aparecen enmascaradas al introducirlas. Evita transmitir la pantalla durante el acceso y el registro.

**¿Cómo entro en una sala?** Usad Arena 228 en las dos consolas. Conecta la Vita al Wi-Fi, abre Batalla online e inicia sesión o crea una cuenta. Para buscar un oponente elige **Partida rápida**. Para jugar con alguien conocido, crea una sala privada, comunícale el código y espera a que elija **Entrar con código**. Cuando los dos aparezcáis en la sala, pulsad **Estoy listo** para seleccionar personajes y escenario. Al terminar podéis volver a la sala para otra partida.

![Sala de espera en la pantalla de Vita con dos jugadores de prueba](sala228.png)

| Qué ves | Para qué sirve | Con quién compartirlo |
| --- | --- | --- |
| Código de sala de 10 caracteres | Invitar a la segunda persona | Solo con la persona invitada |
| Código de vinculación de 12 caracteres | Acceder sin escribir la contraseña de EstudioCases en la Vita | Con nadie. Escríbelo en **Usar un código** |
| Clave de recuperación | Restablecer el acceso a tu cuenta | Con nadie. Apúntala al registrarte |
| Clave local | Abrir el perfil si eliges recordarlo en la Vita | Con nadie. Es propia de tu instalación |

**¿Dónde se guardan mis trofeos?** La lista local está en **Recompensas → Triángulo**. Si activas la sincronización, la Vita envía el progreso de esa partida guardada al perfil de EstudioCases seleccionado. Comprueba el nombre del perfil antes de confirmar. La sincronización se hace al activarla, al volver a usar un perfil que la tenga activada y al salir de la sala si hay avances. Si falla, conserva la partida y vuelve a entrar con la misma cuenta. La colección online muestra los valores confirmados. La sincronización no restaura el progreso de la historia ni sustituye una copia de seguridad.

**¿Cuándo cuenta la partida?** Se registra al confirmar los dos luchadores y el escenario. Abrir la sala y cerrarla antes de la selección no suma partidas. [Luchador mundial y Guerrero mundial](trofeos.md) cuentan diez participaciones y diez partidas como anfitrión, respectivamente, combinando Ad Hoc e Internet. El platino llega al completar los 50 objetivos. Los trofeos son de EstudioCases y no se vinculan a PSN.

**¿Cómo controlo el chat y la voz?** Abre **Comunicación** en la sala. El micrófono comienza apagado. Para apagarlo durante un combate, pulsa SELECT o mantén dos dedos arriba en la pantalla táctil durante 0,35 segundos. Puedes silenciar al rival y denunciar el último mensaje de sala. Autoriza el buzón solo con personas de confianza. La voz, el buzón y los mensajes de sala dependen de los permisos disponibles.

**¿Qué puedo hacer si no conecta?** Comprueba la fecha y hora de la consola y el Wi-Fi. Si no puedes escribir la contraseña, usa **Ver ficha y código QR** y **Vincular mod**. Si la sala conecta pero los jugadores se quedan esperando, prueba otra red. La conexión directa requiere UDP y puede fallar en algunas redes con NAT restrictivo. El juego avisa antes de compartir la dirección IP con el rival. No hay un servidor de retransmisión para el combate.

**¿Cómo cierro la sesión?** Entra en **Mi perfil → Cerrar sesión**. Si el servicio está inaccesible o has perdido la Vita, revoca la instalación desde los ajustes del portal. Mantén en privado las copias de seguridad de `BLVIT0219.ec0` y `BLVIT0219.ec1`. Evita capturas y retransmisiones durante el acceso o la recuperación de cuenta, especialmente en un emulador.

### Qué se comprobó

- El cliente ARM abrió la conexión cifrada con el servicio público de acceso de EC Play 2.1. Se comprobó la ficha pública de dos plazas con los 50 trofeos y el platino.
- En una instancia local del servicio, dos clientes ARM en Vita3K crearon perfiles de prueba, jugaron un combate completo con el mismo resultado final, volvieron a la sala y se reunieron otra vez mediante el código.
- Se probaron la recuperación de cuenta, el cierre de sesiones temporales, las dos autorizaciones de buzón, los mensajes, el silencio y las notas de voz con muestras sintéticas. Se verificó que el platino se concedía al último objetivo y que repetir la sincronización no duplicaba el progreso.
- El modo online libera su proceso al salir. En una prueba de 30 aperturas y cierres del menú como invitado, el uso de memoria dinámica regresó al valor inicial. Los combates usan una conexión directa con retardo de entrada adaptado al iniciar cada partida.

**Queda comprobar el juego entre dos PS Vita físicas en redes distintas**, incluidos la latencia, el rendimiento y el sonido del micrófono. Las capturas son de desarrollo en Vita3K con perfiles de prueba. Los resultados del emulador no permiten asegurar una tasa de imágenes por segundo en la consola.

## English

**Entering a password.** Tap the field or press **X**. The built-in keyboard opens inside the game. Tap a key or use the D-pad and **X**. **L** changes case and **R** cycles through letters, symbols and accents. **Square** deletes one character, **Triangle** accepts the field and **Circle** discards your changes.

**Vita keyboard** is optional for other alphabets. If the system dialog is unavailable, you can keep typing in the game. Passwords and recovery keys are masked during entry. Avoid sharing the screen while signing in or registering.

**Starting a match.** Use Arena 228 on both systems. Connect to Wi-Fi and open **Versus → Online battle**. Sign in or create your account on the Vita. Select **Quick match** or create a private room. Only share its **10-character room code** with your opponent. They should select **Join with a code**. Both players choose **Ready**, then select fighters and a stage. Return to the room for a rematch.

**Account privacy.** The **12-character account link code** from *Vincular mod* is private. Enter it under **Use a code** as an alternative to signing in with a password. Keep the one-time recovery key and the optional local unlock key private as well. If you choose to remember access, protect the two encrypted local files `BLVIT0219.ec0` and `BLVIT0219.ec1`. Sign out in **My profile** or revoke the installation on the portal if you lose the device. Avoid streaming account or recovery screens.

**Trophies.** Your local list remains available in **Rewards → Triangle**. Check your profile before enabling sync. The Vita sends local progress to EstudioCases when you opt in, return to that profile with sync enabled or leave a room with new progress. It does not back up your story save. Ad Hoc and Internet play count toward the two goals for joining or hosting ten confirmed matches. Opening a room alone does not count. The service grants the platinum after 50 goals. This collection is independent of PSN.

**Communication and connectivity.** The microphone is off by default. Press SELECT or hold two fingers in the upper fifth of the touch screen for 0.35 seconds to turn it off in battle. Use **Communication** to mute a player, report their latest room message or allow inbox access. Direct play can reveal your IP address to your opponent. Restrictive NAT or firewalls can block UDP. There is no match relay. Try a different network or local Ad Hoc if needed.

**Test coverage.** The ARM client reached the public EC Play 2.1 access service. Two Vita3K instances completed a match and rejoined the same room on an isolated test service. Account recovery, session cleanup, trophy sync and communications were tested with test accounts and synthetic voice samples. Testing on two physical Vitas across separate networks is still pending. Latency and packet loss can cause stalls.
