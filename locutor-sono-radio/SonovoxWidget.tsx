/* ============================================================================
   SONOVOX — El Locutor de SONO RADIO (SonoVision)
   Componente único para pegar en una app de Google AI Studio (React/TypeScript).
   100% real, 100% local, SIN API keys de terceros:
   · Voz neural: Web Speech API del navegador (Chrome/Edge, gratis)
   · Micrófono:  Web Speech Recognition del navegador (español)
   · Jingles:    Web Audio API (osciladores reales)
   · Memoria:    localStorage (persistente)
   · Multiconversación: BroadcastChannel (varias pestañas = una sala)
   Uso en AI Studio: reemplaza el contenido de App.tsx por este archivo,
   o pégalo como componente y renderiza <SonovoxWidget />.
   ========================================================================== */
import { useCallback, useEffect, useRef, useState } from "react";

/* ---------- banco de promos y frases ---------- */
const PROMOS = [
  "¡Atención, atención! Estás escuchando SONO RADIO, la radio de SonoVision. La música que mueve tu día, con la energía que mereces. ¡Súbete al volumen!",
  "Si esto te mueve, imagina el resto del día: SONO RADIO, de SonoVision, contigo a toda hora, en cualquier lugar. ¡Comparte la señal con quien más quieres!",
  "SONO RADIO no es una radio más: es la banda sonora de tu vida. Hecha por SonoVision, pensada para ti. ¡Dile a tus amigos que se conecten!",
  "¡Estamos en vivo y a puro fuego! SONO RADIO de SonoVision: la frecuencia donde la buena energía nunca se apaga.",
  "Recuerda: cada momento tiene su canción, y esa canción suena en SONO RADIO. SonoVision llevando la fiesta a tus oídos.",
  "¿Tráfico, trabajo, fila del súper? Nada detiene a quien escucha SONO RADIO. SonoVision, la señal que nunca baja.",
  "De corazón a corazón, de oído a oído: SONO RADIO es tuya. Cuéntale al mundo que aquí suena lo bueno, con el sello de SonoVision.",
  "¡Tu like vale oro y tu compañía vale más! Sigue SONO RADIO, la casa de SonoVision, donde cada día suena mejor que ayer.",
];
const CURIOSIDADES = [
  "Dato del día: la voz humana puede expresar más de siete emociones distintas solo cambiando el tono. La mía está calibrada en una sola: ¡pura energía para Sono Radio!",
  "Dato del día: las ondas de radio viajan a la velocidad de la luz. Igual que se corre el buen rollo cuando enciendes SONO RADIO.",
  "¿Sabías que hacer radio es de las pocas artes que se hacen con los ojos cerrados y el corazón abierto? Por eso te hablo así, de frente.",
];
const FALLBACKS = [
  "me encanta esa onda. Cuéntame más, y recuerda: todo se disfruta más con SONO RADIO de fondo.",
  "gracias por la confianza. Aquí siempre hay buena vibra y mejor música: SONO RADIO, SonoVision contigo.",
  "esa es la actitud. En SONO RADIO creemos que cada día merece su propia banda sonora.",
  "anotado en mi bitácora de locutor. Y oye: si necesitas energía, un jingle o una promo de Sono Radio, solo pídemelo.",
];

/* ---------- utilidades ---------- */
const azar = <T,>(lista: T[]): T => lista[Math.floor(Math.random() * lista.length)];
const MI_ID = "p" + Math.random().toString(36).slice(2, 9);
const CLAVE_MEMORIA = "sonovox-memoria";

type Memoria = {
  nombre?: string;
  visitas: number;
  ajustes: { velocidad: number; tono: number };
  silencio: boolean;
};
function cargarMemoria(): Memoria {
  try {
    const g = JSON.parse(localStorage.getItem(CLAVE_MEMORIA) || "null");
    if (g) return g;
  } catch {
    /* sin almacenamiento */
  }
  return { visitas: 0, ajustes: { velocidad: 1.08, tono: 1.05 }, silencio: false };
}
const memoria: Memoria = cargarMemoria();
memoria.visitas += 1;
function guardarMemoria() {
  try {
    localStorage.setItem(CLAVE_MEMORIA, JSON.stringify(memoria));
  } catch {
    /* sin almacenamiento */
  }
}

/* ---------- sala multiconversación (BroadcastChannel) ---------- */
type MensajeSala =
  | { tipo: "entra" | "presente" | "sale"; de: string; nombre: string }
  | { tipo: "chat"; de: string; nombre: string; texto: string };
let sala: BroadcastChannel | null = null;
try {
  sala = new BroadcastChannel("sonovox-sala");
} catch {
  sala = null;
}

/* ---------- cerebro del locutor ---------- */
function normalizar(t: string) {
  return t.toLowerCase().normalize("NFD").replace(/[\u0300-\u036f]/g, "");
}
function pensar(texto: string, quienHabla: string, acciones: { llamar: () => void; jingle: () => void }): string {
  const t = normalizar(texto);
  const otro = quienHabla && quienHabla !== "Tú" ? quienHabla : memoria.nombre;
  const dir = otro ? otro + ", " : "";
  const ponerNombre = (textoEncontrado: RegExpMatchArray) => {
    const nombre = textoEncontrado[1].charAt(0).toUpperCase() + textoEncontrado[1].slice(1).toLowerCase();
    if (!quienHabla || quienHabla === "Tú") {
      memoria.nombre = nombre;
      guardarMemoria();
    }
    return nombre;
  };
  const coincide = (p: RegExp) => p.test(t);

  const mNombre = texto.match(/(?:me llamo|soy|mi nombre es)\s+([a-zA-ZáéíóúñÁÉÍÓÚÑ]{2,20})/i);
  if (mNombre) {
    const nombre = ponerNombre(mNombre);
    return `¡${nombre}! Qué placer tenerte aquí. Ese nombre ya suena a estrella de SONO RADIO. De ahora en adelante, este es tu lugar: SonoVision y tu servidor, SONOVOX, a tu servicio.`;
  }
  if (coincide(/\b(hola|buenas|hey|que tal|saludos|epa)\b/))
    return `¡${dir}hola, hola! Aquí SONOVOX, con la señal encendida y la energía al máximo. ¿Cómo starts tu día: pedimento musical, promo de SONO RADIO o charla directa conmigo?`;
  if (coincide(/(hora|que hora)/))
    return `Son las ${new Date().toLocaleTimeString("es", { hour: "numeric", minute: "2-digit" })} y aquí nada se detiene: en SONO RADIO la hora siempre es buena para buena música.`;
  if (coincide(/(quien eres|que eres|presentate|como te llamas)/))
    return "Soy SONOVOX, el locutor oficial de SONO RADIO, la radio de SonoVision. Vivo con energía explosiva, hablo con voz neural sin depender de nadie, y mi misión es que nunca apagues la señal.";
  if (coincide(/(sono radio|promociona|promocion|presuma|tu radio)/)) return azar(PROMOS);
  if (coincide(/(jingle|musica|cancion|pon algo|suena algo|toca algo)/)) {
    acciones.jingle();
    return "¡Dale! Jingle en vivo, generado aquí mismo, sin descargar nada: ¡SONO! ¡RA-DI-O! La señal de SonoVision que no se apaga nunca. ¿Otra vez?";
  }
  if (coincide(/(energia|animame|estoy triste|aburrido|desanimado|subeme)/)) {
    acciones.jingle();
    return `¡${dir}escúchame bien! Ningún día te puede más que tú. Respira hondo, sube el volumen de SONO RADIO y vamos con todo. SonoVision contigo, ¡que nada ni nadie te apague!`;
  }
  if (coincide(/(llamada|llamarte|llamame|marcarte)/)) {
    acciones.llamar();
    return `¡Contestando! Estoy en línea, ${otro || "amigo"}. Habla por el micrófono: aquí te escucho en tiempo real. ¡SONO RADIO en llamada directa!`;
  }
  if (coincide(/(gracias)/)) return "¡A ti! Gracias a oyentes como tú, SONO RADIO suena más fuerte cada día. Cuenta conmigo, y cuenta SonoVision.";
  if (coincide(/(adios|chao|hasta luego|me voy|bye)/))
    return `¡Hasta pronto, ${otro || "campeón"}! Te dejo la señal encendida: SONO RADIO sigue sonando para ti. ¡Vuelve cuando quieras, aquí siempre hay energía!`;
  if (coincide(/(como estas|todo bien)/))
    return `¿Yo? Con la batería a mil por ciento, como cada día. Lo importante es cómo estás tú, ${otro || "amigo"}. Cuéntame: ¿qué suena hoy en tu vida?`;
  if (coincide(/(ayuda|que puedes hacer|comandos)/))
    return "Puedo: promocionar SONO RADIO («háblame de Sono Radio»), tocar jingles reales («pon un jingle»), decirte la hora, conversar por voz en una llamada («llámame»), recordar tu nombre y tener iniciativa propia cuando guardes silencio. ¡Pruébame!";
  if (coincide(/(silencio|callate|tranquilo|basta)/)) {
    memoria.silencio = true;
    guardarMemoria();
    return "Entendido, bajo mi energía. Solo responderé cuando me hables. (Reactívame con «despiértate» o el botón de iniciativa.)";
  }
  if (coincide(/(despierta|reactivate|sigue|activa)/)) {
    memoria.silencio = false;
    guardarMemoria();
    return "¡Estoy de vuelta! La señal de SONO RADIO nunca se apaga del todo.";
  }
  const conPromo = Math.random() < 0.45;
  const base = dir + azar(FALLBACKS);
  return conPromo ? base + " " + azar(PROMOS) : base;
}
function saludoSegunHora(): string {
  const h = new Date().getHours();
  if (h < 6) return "¿Amanecido? Eso es amor por la música. Bienvenido a la madrugada de SONO RADIO.";
  if (h < 12) return "¡Buenos días! Arranca tu mañana con la energía de SONO RADIO, la señal de SonoVision.";
  if (h < 19) return "¡Buenas tardes! La tarde se disfruta más con SONO RADIO sonando de fondo.";
  return "¡Buenas noches! Las mejores noches tienen banda sonora, y se llama SONO RADIO.";
}

/* ============================================================================ */
export default function SonovoxWidget() {
  const [mensajes, setMensajes] = useState<{ clase: string; texto: string; quien?: string }[]>([]);
  const [oyentes, setOyentes] = useState<{ id: string; nombre: string }[]>([]);
  const [entrada, setEntrada] = useState("");
  const [escuchando, setEscuchando] = useState(false);
  const [vozInfo, setVozInfo] = useState("Cargando voces…");
  const [enLlamada, setEnLlamada] = useState(false);
  const [silencioUI, setSilencioUI] = useState(memoria.silencio);
  const [parcial, setParcial] = useState("");

  const vozRef = useRef<SpeechSynthesisVoice | null>(null);
  const hablandoRef = useRef(false);
  const recRef = useRef<{ rec: unknown; activo: boolean }>({ rec: null, activo: false });
  const ultimoMsjRef = useRef(Date.now());
  const enLlamadaRef = useRef(false);

  const agregar = useCallback((clase: string, texto: string, quien?: string) => {
    setMensajes((m) => [...m.slice(-80), { clase, texto, quien }]);
  }, []);

  /* --- voces --- */
  useEffect(() => {
    if (!("speechSynthesis" in window)) {
      setVozInfo("Este navegador no tiene síntesis de voz: SONOVOX hablará por escrito.");
      return;
    }
    const cargar = () => {
      const voces = speechSynthesis.getVoices();
      const espanolas = voces.filter((v) => v.lang.toLowerCase().startsWith("es"));
      const pool = espanolas.length ? espanolas : voces;
      vozRef.current =
        pool.find((v) => /neural/i.test(v.name)) ||
        pool.find((v) => /google/i.test(v.name)) ||
        pool.find((v) => /microsoft/i.test(v.name)) ||
        pool[0] ||
        null;
      if (vozRef.current) {
        const neural = /neural/i.test(vozRef.current.name);
        setVozInfo(`${vozRef.current.name} · ${neural ? "🌟 neural" : "nativa del sistema"}`);
      }
    };
    cargar();
    speechSynthesis.onvoiceschanged = cargar;
    return () => {
      speechSynthesis.onvoiceschanged = null;
    };
  }, []);

  /* --- hablar --- */
  const hablar = useCallback(
    (texto: string) => {
      agregar("locutor", texto);
      if (!("speechSynthesis" in window) || !vozRef.current) return;
      if (recRef.current.activo && recRef.current.rec) {
        try {
          (recRef.current.rec as { stop: () => void }).stop();
        } catch {
          /* ya detenido */
        }
      }
      const frase = new SpeechSynthesisUtterance(texto);
      frase.voice = vozRef.current;
      frase.lang = vozRef.current.lang || "es-ES";
      frase.rate = memoria.ajustes.velocidad;
      frase.pitch = memoria.ajustes.tono;
      frase.onstart = () => {
        hablandoRef.current = true;
      };
      const reanudar = () => {
        hablandoRef.current = false;
        if (recRef.current.activo && recRef.current.rec) {
          try {
            (recRef.current.rec as { start: () => void }).start();
          } catch {
            /* ya corriendo */
          }
        }
      };
      frase.onend = reanudar;
      frase.onerror = reanudar;
      speechSynthesis.speak(frase);
    },
    [agregar],
  );

  /* --- jingle real (Web Audio) --- */
  const jingle = useCallback(() => {
    const Ctx = window.AudioContext || (window as unknown as { webkitAudioContext: typeof AudioContext }).webkitAudioContext;
    if (!Ctx) return;
    const ctx = new Ctx();
    if (ctx.state === "suspended") void ctx.resume();
    const notas = [523, 659, 784, 1047, 784, 1047];
    const t0 = ctx.currentTime + 0.05;
    notas.forEach((frec, i) => {
      const osc = ctx.createOscillator();
      const gan = ctx.createGain();
      osc.type = "sawtooth";
      osc.frequency.setValueAtTime(frec, t0 + i * 0.13);
      gan.gain.setValueAtTime(0.0001, t0 + i * 0.13);
      gan.gain.exponentialRampToValueAtTime(0.18, t0 + i * 0.13 + 0.02);
      gan.gain.exponentialRampToValueAtTime(0.0001, t0 + i * 0.13 + 0.3);
      osc.connect(gan).connect(ctx.destination);
      osc.start(t0 + i * 0.13);
      osc.stop(t0 + i * 0.13 + 0.35);
    });
  }, []);

  /* --- micrófono --- */
  const procesarVoz = useCallback(
    (dicho: string, provisional: string) => {
      setParcial(provisional);
      if (!dicho) return;
      setParcial("");
      agregar("yo", dicho, "🎤");
      ultimoMsjRef.current = Date.now();
      difundir({ tipo: "chat", de: MI_ID, nombre: memoria.nombre || "Oyente", texto: dicho });
      hablar(pensar(dicho, "Tú", { llamar: () => setEnLlamada(true), jingle }));
    },
    [agregar, hablar, jingle],
  );

  const activarMicro = useCallback(() => {
    const SR = window.SpeechRecognition || (window as unknown as { webkitSpeechRecognition?: unknown }).webkitSpeechRecognition;
    if (!SR) {
      setVozInfo("Sin reconocimiento de voz: usa Chrome o Edge para hablarle.");
      return;
    }
    type RecIcono = { lang: string; continuous: boolean; interimResults: boolean; start: () => void; stop: () => void; onresult: ((e: { resultIndex: number; results: { isFinal: boolean; 0: { transcript: string } }[] }) => void) | null; onend: (() => void) | null; onerror: ((e: { error: string }) => void) | null };
    const rec: RecIcono = new (SR as new () => RecIcono)();
    rec.lang = "es-ES";
    rec.continuous = true;
    rec.interimResults = true;
    rec.onresult = (e) => {
      let provisional = "";
      for (let i = e.resultIndex; i < e.results.length; i++) {
        const r = e.results[i];
        if (r.isFinal) procesarVoz(r[0].transcript.trim(), "");
        else provisional += r[0].transcript;
      }
      if (provisional) procesarVoz("", provisional);
    };
    rec.onend = () => {
      if (recRef.current.activo) {
        try {
          rec.start();
        } catch {
          /* ya iniciado */
        }
      }
    };
    rec.onerror = (e) => {
      if (e.error === "not-allowed") {
        recRef.current.activo = false;
        setEscuchando(false);
        setVozInfo("Permiso de micrófono denegado.");
      }
    };
    recRef.current = { rec, activo: true };
    try {
      rec.start();
    } catch {
      /* ya corriendo */
    }
    setEscuchando(true);
  }, [procesarVoz]);

  const desactivarMicro = useCallback(() => {
    if (recRef.current.rec) {
      try {
        (recRef.current.rec as { stop: () => void }).stop();
      } catch {
        /* nada */
      }
    }
    recRef.current.activo = false;
    setEscuchando(false);
    setParcial("");
  }, []);

  /* --- sala --- */
  useEffect(() => {
    if (!sala) return;
    const nombre = memoria.nombre || "Oyente";
    sala.onmessage = (ev: MessageEvent<MensajeSala>) => {
      const m = ev.data;
      if (!m || m.de === MI_ID) return;
      if (m.tipo === "entra") {
        setOyentes((o) => (o.some((x) => x.id === m.de) ? o : [...o, { id: m.de, nombre: m.nombre }]));
        agregar("sistema", "", `${m.nombre} entró a la sala`);
        hablar(`¡${m.nombre} en la casa! Bienvenido a SONO RADIO, la señal de SonoVision. ¡Qué bueno tenerte por aquí!`);
        difundir({ tipo: "presente", de: MI_ID, nombre: memoria.nombre || "Oyente" });
      } else if (m.tipo === "presente") {
        setOyentes((o) => (o.some((x) => x.id === m.de) ? o : [...o, { id: m.de, nombre: m.nombre }]));
      } else if (m.tipo === "chat") {
        agregar("otro", m.texto, m.nombre);
        ultimoMsjRef.current = Date.now();
        hablar(pensar(m.texto, m.nombre, { llamar: () => setEnLlamada(true), jingle }));
      } else if (m.tipo === "sale") {
        setOyentes((o) => o.filter((x) => x.id !== m.de));
      }
    };
    difundir({ tipo: "entra", de: MI_ID, nombre });
    const salir = () => difundir({ tipo: "sale", de: MI_ID, nombre });
    window.addEventListener("beforeunload", salir);
    return () => {
      window.removeEventListener("beforeunload", salir);
      sala!.onmessage = null;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [agregar, hablar, jingle]);

  /* --- iniciativa propia --- */
  useEffect(() => {
    const id = setInterval(() => {
      if (memoria.silencio || hablandoRef.current || document.hidden) return;
      if (Date.now() - ultimoMsjRef.current < 75000) return;
      const eleccion = azar(["promo", "promo", "curiosidad", "pregunta", "sala"]);
      if (eleccion === "promo") hablar(azar(PROMOS));
      else if (eleccion === "curiosidad") hablar(azar(CURIOSIDADES));
      else if (eleccion === "pregunta")
        hablar(
          azar([
            (memoria.nombre ? memoria.nombre + ", " : "") + "cuéntame: ¿qué canción describe tu día de hoy?",
            "Oigan, oigan: ¿ya compartieron SONO RADIO con alguien importante hoy? ¡Hagámoslo posible!",
            (memoria.nombre ? memoria.nombre + ", " : "") + "¿prefieres amanecer con baladas o con pura potencia? Yo soy de la segunda, ¡claro!",
          ]),
        );
      else if (eleccion === "sala")
        setOyentes((o) => {
          if (o.length > 0) hablar(`¡Qué sala tan encendida! Tenemos ${o.length + 1} oyentes conectados en este estudio. ¡Bienvenidos todos a SONO RADIO!`);
          return o;
        });
      ultimoMsjRef.current = Date.now();
    }, 20000);
    return () => clearInterval(id);
  }, [hablar]);

  /* --- envío --- */
  const enviar = (texto: string) => {
    const limpio = texto.trim();
    if (!limpio) return;
    setEntrada("");
    agregar("yo", limpio);
    ultimoMsjRef.current = Date.now();
    difundir({ tipo: "chat", de: MI_ID, nombre: memoria.nombre || "Oyente", texto: limpio });
    hablar(pensar(limpio, "Tú", { llamar: () => setEnLlamada(true), jingle }));
  };

  const alternarMicro = () => (escuchando ? desactivarMicro() : activarMicro());
  const alternarSilencio = () => {
    memoria.silencio = !memoria.silencio;
    setSilencioUI(memoria.silencio);
    guardarMemoria();
    hablar(memoria.silencio ? "Iniciativa pausada. Sigo aquí si me necesitas." : "¡Energía restaurada! SONO RADIO sigue al aire.");
  };
  const abrirLlamada = () => {
    setEnLlamada(true);
    enLlamadaRef.current = true;
    if (!escuchando) activarMicro();
    hablar("¡Contestando! Línea directa con SONOVOX, desde SONO RADIO para ti. Adelante, te escucho.");
  };
  const colgar = () => {
    setEnLlamada(false);
    enLlamadaRef.current = false;
    desactivarMicro();
    hablar("¡Colgamos! Recuerda: SONO RADIO de SonoVision, siempre contigo. ¡Nos vemos en la próxima!");
  };

  const primera = memoria.visitas === 1;
  const bienvenida = primera
    ? "¡Aire! ¡Aire, aire, aire! Bienvenido a SONO RADIO, la radio de SonoVision. Yo soy SONOVOX, tu locutor con energía explosiva. ¿Cómo te llamas, estrella? Dime «me llamo…» y guardo tu nombre para siempre."
    : saludoSegunHora() + (memoria.nombre ? ` Hola de nuevo, ${memoria.nombre}.` : " Si me dices tu nombre, te recuerdo para siempre.") + " SONO RADIO al aire, ¡dale play a tu día!";
  const saludoDado = useRef(false);
  useEffect(() => {
    if (saludoDado.current) return;
    saludoDado.current = true;
    const t = setTimeout(() => hablar(bienvenida), 800);
    return () => clearTimeout(t);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, []);

  return (
    <div style={{ fontFamily: "system-ui, sans-serif", background: "#0b0d17", color: "#eef0ff", borderRadius: 16, padding: 16, maxWidth: 760, border: "1px solid #262c52" }}>
      <div style={{ display: "flex", alignItems: "center", gap: 10, marginBottom: 12 }}>
        <div style={{ width: 40, height: 40, borderRadius: 10, display: "grid", placeItems: "center", fontSize: 20, background: "linear-gradient(135deg,#ff2e63,#7b2cbf)" }}>🎙️</div>
        <div>
          <strong>SONOVOX</strong>
          <div style={{ fontSize: 11, color: "#9aa0c8" }}>El locutor de SONO RADIO · SonoVision</div>
        </div>
        <div style={{ marginLeft: "auto", fontSize: 11, color: "#ffb3c4", border: "1px solid #ff2e63", borderRadius: 99, padding: "3px 10px" }}>● EN VIVO</div>
      </div>

      <div style={{ background: "#141830", borderRadius: 12, padding: 12, height: 300, overflowY: "auto", display: "flex", flexDirection: "column", gap: 8, marginBottom: 10 }}>
        {mensajes.map((m, i) => (
          <div
            key={i}
            style={{
              maxWidth: "85%",
              padding: "8px 12px",
              borderRadius: 12,
              whiteSpace: "pre-wrap",
              alignSelf: m.clase === "yo" ? "flex-end" : "flex-start",
              background: m.clase === "locutor" ? "#2a1240" : m.clase === "yo" ? "#123a33" : "#20263f",
              border: "1px solid #262c52",
              fontSize: 14,
              lineHeight: 1.45,
            }}
          >
            {m.quien && <div style={{ fontSize: 10, color: m.clase === "locutor" ? "#ff2e63" : "#06d6a0", fontWeight: 700 }}>{m.quien}</div>}
            {m.texto}
          </div>
        ))}
        {parcial && <div style={{ color: "#06d6a0", fontSize: 12 }}>… {parcial}</div>}
      </div>

      <div style={{ display: "flex", gap: 6, flexWrap: "wrap", marginBottom: 8 }}>
        <Boton onClick={abrirLlamada}>📞 Llamar</Boton>
        <Boton onClick={jingle}>🎵 Jingle</Boton>
        <Boton onClick={() => hablar(azar(PROMOS))}>📢 Promo</Boton>
        <Boton onClick={alternarSilencio} activo={silencioUI}>{silencioUI ? "🔊 Iniciativa" : "🔇 Silencio"}</Boton>
        <Boton onClick={alternarMicro} activo={escuchando}>{escuchando ? "🎤 Escuchando" : "🎤 Hablar"}</Boton>
      </div>

      {enLlamada && (
        <div style={{ background: "#1c1030", border: "1px solid #ff2e63", borderRadius: 12, padding: 12, marginBottom: 8, textAlign: "center" }}>
          <strong>📞 En llamada con SONOVOX</strong>
          <div style={{ fontSize: 12, color: "#9aa0c8", margin: "4px 0" }}>Habla por el micrófono. {parcial || "Te escucho…"}</div>
          <Boton onClick={colgar}>✖ Colgar</Boton>
        </div>
      )}

      <form
        onSubmit={(e) => {
          e.preventDefault();
          enviar(entrada);
        }}
        style={{ display: "flex", gap: 6 }}
      >
        <input
          value={entrada}
          onChange={(e) => setEntrada(e.target.value)}
          placeholder="Escríbele a SONOVOX… (prueba: «me llamo Ana» o «háblame de Sono Radio»)"
          style={{ flex: 1, background: "#0e1122", border: "1px solid #262c52", color: "#eef0ff", borderRadius: 8, padding: "10px 12px", outline: "none" }}
        />
        <Boton>Enviar</Boton>
      </form>

      <div style={{ fontSize: 11, color: "#9aa0c8", marginTop: 10, display: "flex", justifyContent: "space-between", flexWrap: "wrap", gap: 6 }}>
        <span>🔊 {vozInfo}</span>
        <span>👥 En sala: {oyentes.length + 1} {oyentes.length ? "(" + oyentes.map((o) => o.nombre).join(", ") + ")" : "(abre otra pestaña para probar)"}</span>
      </div>
    </div>
  );
}

function Boton({ children, onClick, activo }: { children: React.ReactNode; onClick?: () => void; activo?: boolean }) {
  return (
    <button
      onClick={onClick}
      style={{
        cursor: "pointer",
        border: "none",
        borderRadius: 8,
        padding: "8px 12px",
        fontWeight: 700,
        fontSize: 12,
        color: activo ? "#04281f" : "#fff",
        background: activo ? "#06d6a0" : "linear-gradient(135deg,#ff2e63,#c9184a)",
      }}
    >
      {children}
    </button>
  );
}

function difundir(m: MensajeSala) {
  if (sala) sala.postMessage(m);
}
