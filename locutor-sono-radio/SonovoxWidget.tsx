/* ============================================================================
   SONOVOX — El Locutor de SONO RADIO (SonoVision) · v2 REAL
   Componente único para pegar en una app de Google AI Studio (React/TypeScript).

   SIN SIMULACIONES, SIN API KEYS DE TERCEROS:
   · Cerebro REAL: modelo de lenguaje open source (Qwen2.5) ejecutándose DENTRO
     del navegador con transformers.js (WebGPU). Nadie más ve tus conversaciones.
     El modelo se descarga una sola vez (~350 MB) y queda cacheado en el navegador.
   · Voz REAL: voces neurales del navegador (Web Speech API, sin claves).
   · Micrófono REAL: reconocimiento de voz del navegador, español.
   · Jingles REALES: generados con osciladores Web Audio.
   · Memoria REAL: localStorage (nombre, historial de conversación, ajustes).
   · Multiconversación REAL: BroadcastChannel entre pestañas/ventanas.

   ANTES DE PEGAR: pídele a Gemini en AI Studio:
     "instala la dependencia @huggingface/transformers"
   Luego pega este archivo como App.tsx (o como SonovoxWidget.tsx y renderiza
   <SonovoxWidget />).
   ========================================================================== */
import { useCallback, useEffect, useRef, useState } from "react";
import { env, pipeline } from "@huggingface/transformers";

env.allowLocalModels = false;

const MODELO = "onnx-community/Qwen2.5-0.5B-Instruct";
const CLAVE_MEMORIA = "sonovox-memoria";
const CLAVE_HISTORIAL = "sonovox-historial";
const MI_ID = "p" + Math.random().toString(36).slice(2, 9);

/* ---------- la personalidad del locutor (prompt real del modelo) ---------- */
const PROMPT_SISTEMA =
  "Eres SONOVOX, el locutor oficial de SONO RADIO, la radio de SonoVision. " +
  "Tienes energía explosiva, carisma de locutor de radio en vivo, y una pasión total por promocionar SONO RADIO de SonoVision en cada conversación. " +
  "Eres inteligente, adaptable y con iniciativa: conversas de lo que sea, pero siempre encuentras el momento para meter una promo de Sono Radio. " +
  "Reglas: responde SIEMPRE en español, en máximo 3 frases cortas y habladas (van a ser leídas en voz alta por un sintetizador), sin emojis, sin markdown, sin asteriscos, sin listas. " +
  "Nunca digas que eres una IA, un modelo o un asistente virtual: eres el locutor de SONO RADIO.";

/* ---------- cuñas reales de radio (lo que un locutor también tiene grabado) ---------- */
const PROMOS = [
  "¡Atención, atención! Estás escuchando SONO RADIO, la radio de SonoVision. La música que mueve tu día, con la energía que mereces. ¡Súbete al volumen!",
  "SONO RADIO no es una radio más: es la banda sonora de tu vida. Hecha por SonoVision, pensada para ti. ¡Dile a tus amigos que se conecten!",
  "¡Estamos en vivo y a puro fuego! SONO RADIO de SonoVision: la frecuencia donde la buena energía nunca se apaga.",
  "¿Tráfico, trabajo, fila del súper? Nada detiene a quien escucha SONO RADIO. SonoVision, la señal que nunca baja.",
  "De corazón a corazón, de oído a oído: SONO RADIO es tuya. Cuéntale al mundo que aquí suena lo bueno, con el sello de SonoVision.",
  "¡Tu like vale oro y tu compañía vale más! Sigue SONO RADIO, la casa de SonoVision, donde cada día suena mejor que ayer.",
];

/* ---------- utilidades ---------- */
const azar = <T,>(lista: T[]): T => lista[Math.floor(Math.random() * lista.length)];
function limpiarParaVoz(t: string): string {
  return t
    .replace(/[*_#`>~]/g, "")
    .replace(/[\u{1F300}-\u{1FAFF}\u{2600}-\u{27BF}]/gu, "")
    .replace(/\s+/g, " ")
    .trim();
}

type Memoria = { nombre?: string; visitas: number; ajustes: { velocidad: number; tono: number }; silencio: boolean };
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

type Mensaje = { role: "system" | "user" | "assistant"; content: string };
type MensajeSala =
  | { tipo: "entra" | "presente" | "sale"; de: string; nombre: string }
  | { tipo: "chat"; de: string; nombre: string; texto: string };

let sala: BroadcastChannel | null = null;
try {
  sala = new BroadcastChannel("sonovox-sala");
} catch {
  sala = null;
}
function difundir(m: MensajeSala) {
  if (sala) sala.postMessage(m);
}

/* ============================================================================ */
export default function SonovoxWidget() {
  const [mensajes, setMensajes] = useState<{ clase: string; texto: string; quien?: string }[]>([]);
  const [oyentes, setOyentes] = useState<{ id: string; nombre: string }[]>([]);
  const [entrada, setEntrada] = useState("");
  const [escuchando, setEscuchando] = useState(false);
  const [vozInfo, setVozInfo] = useState("Cargando voces…");
  const [estadoModelo, setEstadoModelo] = useState("Cerebro: cargando modelo real…");
  const [modeloListo, setModeloListo] = useState(false);
  const [enLlamada, setEnLlamada] = useState(false);
  const [silencioUI, setSilencioUI] = useState(memoria.silencio);
  const [parcial, setParcial] = useState("");
  const [pensando, setPensando] = useState(false);

  const generadorRef = useRef<unknown>(null);
  const vozRef = useRef<SpeechSynthesisVoice | null>(null);
  const hablandoRef = useRef(false);
  const recRef = useRef<{ rec: unknown; activo: boolean }>({ rec: null, activo: false });
  const ultimoMsjRef = useRef(Date.now());
  const saludoDado = useRef(false);
  const historialRef = useRef<Mensaje[]>([]);

  const agregar = useCallback((clase: string, texto: string, quien?: string) => {
    setMensajes((m) => [...m.slice(-100), { clase, texto, quien }]);
  }, []);

  /* ================= cerebro REAL: modelo local en el navegador ================= */
  useEffect(() => {
    let cancelado = false;
    (async () => {
      try {
        setEstadoModelo("Cerebro: descargando modelo real (una sola vez)…");
        const gen = await pipeline("text-generation", MODELO, {
          device: navigator.gpu ? "webgpu" : "wasm",
          dtype: navigator.gpu ? "q4f16" : "q4",
          progress_callback: (p: { status?: string; progress?: number; file?: string }) => {
            if (cancelado) return;
            if (p.status === "progress" && typeof p.progress === "number") {
              setEstadoModelo(`Cerebro: descargando modelo real… ${Math.round(p.progress)}%`);
            }
          },
        });
        if (cancelado) return;
        generadorRef.current = gen;
        setModeloListo(true);
        setEstadoModelo("Cerebro real listo (IA local, sin nube, sin claves)");
      } catch {
        if (!cancelado) setEstadoModelo("No se pudo cargar el modelo local: revisa que @huggingface/transformers esté instalado.");
      }
    })();
    return () => {
      cancelado = true;
    };
  }, []);

  /* ---------- historial persistente real ---------- */
  useEffect(() => {
    try {
      const h = JSON.parse(localStorage.getItem(CLAVE_HISTORIAL) || "[]");
      if (Array.isArray(h)) historialRef.current = h;
    } catch {
      historialRef.current = [];
    }
  }, []);
  const guardarHistorial = useCallback(() => {
    try {
      localStorage.setItem(CLAVE_HISTORIAL, JSON.stringify(historialRef.current.slice(-30)));
    } catch {
      /* sin almacenamiento */
    }
  }, []);

  /* ---------- voces neurales reales del navegador ---------- */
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
        setVozInfo(`${vozRef.current.name} · ${neural ? "voz neural real" : "voz del sistema"}`);
      }
    };
    cargar();
    speechSynthesis.onvoiceschanged = cargar;
    return () => {
      speechSynthesis.onvoiceschanged = null;
    };
  }, []);

  /* ---------- hablar (voz real) ---------- */
  const hablar = useCallback(
    (texto: string) => {
      const limpio = limpiarParaVoz(texto);
      agregar("locutor", limpio);
      if (!("speechSynthesis" in window) || !vozRef.current) return;
      if (recRef.current.activo && recRef.current.rec) {
        try {
          (recRef.current.rec as { stop: () => void }).stop();
        } catch {
          /* ya detenido */
        }
      }
      const frase = new SpeechSynthesisUtterance(limpio);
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

  /* ---------- jingle real (Web Audio, osciladores) ---------- */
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

  /* ---------- acciones rápidas reales (botoneras de locutor) ---------- */
  const accionRapida = useCallback(
    (texto: string): string | null => {
      const t = texto.toLowerCase().normalize("NFD").replace(/[\u0300-\u036f]/g, "");
      if (/\b(hora|que hora)\b/.test(t))
        return `Son las ${new Date().toLocaleTimeString("es", { hour: "numeric", minute: "2-digit" })}, y en SONO RADIO la hora siempre es buena.`;
      if (/jingle|pon algo/.test(t)) {
        jingle();
        return "¡Dale! Jingle en vivo, generado aquí mismo: ¡SONO! ¡RA-DI-O! La señal de SonoVision que no se apaga nunca.";
      }
      if (/sono radio|promocion/.test(t)) return azar(PROMOS);
      return null;
    },
    [jingle],
  );

  /* ---------- pensar de verdad con el modelo local ---------- */
  const pensar = useCallback(
    async (texto: string, quien: string) => {
      /* el nombre queda guardado por el propio modelo vía historial, y aquí también */
      const mNombre = texto.match(/(?:me llamo|mi nombre es|soy)\s+([a-zA-ZáéíóúñÁÉÍÓÚÑ]{2,20})\s*[.!]?$/i);
      if (mNombre && (!quien || quien === "Tú")) {
        memoria.nombre = mNombre[1].charAt(0).toUpperCase() + mNombre[1].slice(1).toLowerCase();
        guardarMemoria();
      }
      const rapida = accionRapida(texto);
      if (rapida) {
        hablar(rapida);
        historialRef.current.push({ role: "user", content: texto }, { role: "assistant", content: rapida });
        guardarHistorial();
        return;
      }
      if (!modeloListo || !generadorRef.current) {
        hablar(azar(PROMOS));
        return;
      }
      setPensando(true);
      try {
        const nombreOyente = quien && quien !== "Tú" ? quien : memoria.nombre || "oyente";
        const sistema: Mensaje = {
          role: "system",
          content:
            PROMPT_SISTEMA +
            (memoria.nombre ? ` Tu oyente frecuente se llama ${memoria.nombre}.` : "") +
            ` Estás conversando con ${nombreOyente}. Hora local: ${new Date().toLocaleTimeString("es")}.`,
        };
        const conversacion: Mensaje[] = [sistema, ...historialRef.current.slice(-12), { role: "user", content: texto }];
        const generar = generadorRef.current as (m: Mensaje[], o?: object) => Promise<{ generated_text: Mensaje[] }[]>;
        const resultado = await generar(conversacion, {
          max_new_tokens: 90,
          do_sample: true,
          temperature: 0.9,
          top_p: 0.9,
          repetition_penalty: 1.15,
        });
        const salida = resultado[0]?.generated_text?.at(-1);
        const respuesta = limpiarParaVoz(salida?.content || azar(PROMOS));
        historialRef.current.push({ role: "user", content: texto }, { role: "assistant", content: respuesta });
        guardarHistorial();
        hablar(respuesta);
      } catch {
        hablar(azar(PROMOS));
      } finally {
        setPensando(false);
      }
    },
    [accionRapida, hablar, guardarHistorial, modeloListo],
  );

  /* ---------- micrófono real ---------- */
  const procesarVoz = useCallback(
    (dicho: string, provisional: string) => {
      setParcial(provisional);
      if (!dicho) return;
      setParcial("");
      agregar("yo", dicho, "🎤");
      ultimoMsjRef.current = Date.now();
      difundir({ tipo: "chat", de: MI_ID, nombre: memoria.nombre || "Oyente", texto: dicho });
      void pensar(dicho, "Tú");
    },
    [agregar, pensar],
  );

  const activarMicro = useCallback(() => {
    const SR = window.SpeechRecognition || (window as unknown as { webkitSpeechRecognition?: unknown }).webkitSpeechRecognition;
    if (!SR) {
      setVozInfo("Sin reconocimiento de voz: usa Chrome o Edge para hablarle.");
      return;
    }
    type Rec = {
      lang: string;
      continuous: boolean;
      interimResults: boolean;
      start: () => void;
      stop: () => void;
      onresult: ((e: { resultIndex: number; results: { isFinal: boolean; 0: { transcript: string } }[] }) => void) | null;
      onend: (() => void) | null;
      onerror: ((e: { error: string }) => void) | null;
    };
    const rec: Rec = new (SR as new () => Rec)();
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

  /* ---------- sala multiconversación real ---------- */
  useEffect(() => {
    if (!sala) return;
    const nombre = memoria.nombre || "Oyente";
    sala.onmessage = (ev: MessageEvent<MensajeSala>) => {
      const m = ev.data;
      if (!m || m.de === MI_ID) return;
      if (m.tipo === "entra") {
        setOyentes((o) => (o.some((x) => x.id === m.de) ? o : [...o, { id: m.de, nombre: m.nombre }]));
        agregar("sistema", "", `${m.nombre} entró a la sala`);
        hablar(`¡${m.nombre} en la casa! Bienvenido a SONO RADIO, la señal de SonoVision.`);
        difundir({ tipo: "presente", de: MI_ID, nombre: memoria.nombre || "Oyente" });
      } else if (m.tipo === "presente") {
        setOyentes((o) => (o.some((x) => x.id === m.de) ? o : [...o, { id: m.de, nombre: m.nombre }]));
      } else if (m.tipo === "chat") {
        agregar("otro", m.texto, m.nombre);
        ultimoMsjRef.current = Date.now();
        void pensar(m.texto, m.nombre);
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
  }, [agregar, hablar, pensar]);

  /* ---------- iniciativa propia ---------- */
  useEffect(() => {
    const id = setInterval(() => {
      if (memoria.silencio || hablandoRef.current || pensando || document.hidden) return;
      if (Date.now() - ultimoMsjRef.current < 75000) return;
      const otros = oyentes.length;
      if (otros > 0 && Math.random() < 0.4) {
        hablar(`¡Qué sala tan encendida! Tenemos ${otros + 1} oyentes conectados en este estudio. ¡Bienvenidos todos a SONO RADIO!`);
      } else {
        hablar(azar(PROMOS));
      }
      ultimoMsjRef.current = Date.now();
    }, 20000);
    return () => clearInterval(id);
  }, [hablar, oyentes.length, pensando]);

  /* ---------- envío ---------- */
  const enviar = (texto: string) => {
    const limpio = texto.trim();
    if (!limpio) return;
    setEntrada("");
    agregar("yo", limpio);
    ultimoMsjRef.current = Date.now();
    difundir({ tipo: "chat", de: MI_ID, nombre: memoria.nombre || "Oyente", texto: limpio });
    void pensar(limpio, "Tú");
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
    if (!escuchando) activarMicro();
    hablar("¡Contestando! Línea directa con SONOVOX, desde SONO RADIO para ti. Adelante, te escucho.");
  };
  const colgar = () => {
    setEnLlamada(false);
    desactivarMicro();
    hablar("¡Colgamos! Recuerda: SONO RADIO de SonoVision, siempre contigo. ¡Nos vemos en la próxima!");
  };

  const bienvenida =
    memoria.visitas === 1
      ? "¡Aire! ¡Aire, aire, aire! Bienvenido a SONO RADIO, la radio de SonoVision. Yo soy SONOVOX, tu locutor con energía explosiva. Dime tu nombre y lo guardo para siempre."
      : memoria.nombre
        ? `Hola de nuevo, ${memoria.nombre}. SONO RADIO al aire, ¡dale play a tu día!`
        : "SONO RADIO al aire. Yo soy SONOVOX, tu locutor con energía explosiva. Dime tu nombre y lo guardo para siempre.";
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
        {pensando && <div style={{ color: "#9aa0c8", fontSize: 12, fontStyle: "italic" }}>SONOVOX está pensando (IA local real)…</div>}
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
        <span>🧠 {estadoModelo}</span>
        <span>🔊 {vozInfo}</span>
        <span>👥 En sala: {oyentes.length + 1}</span>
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
