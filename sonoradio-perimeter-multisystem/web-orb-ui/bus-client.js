/* bus-client.js — cliente real del bus WebSocket + REST del orquestador.
   Uso:
     const bus = new BusCliente("ws://localhost:8080/ws/bus", "http://localhost:8080");
     bus.on("perimeter_event", (e) => console.log("evento", e));
     bus.on("action_dispatch", (d) => console.log("despacho", d));
     bus.conectar();
     bus.reportarEvento({ zone: "porton", severity: "medium", confidence: 0.8, ... });
     await bus.confirmar911("911-1700000000", true);
*/
class BusCliente {
  constructor(urlWs, urlHttp) {
    this.urlWs = urlWs || "ws://localhost:8080/ws/bus";
    this.urlHttp = urlHttp || "http://localhost:8080";
    this.oyentes = {};
    this.ws = null;
    this.reintentos = 0;
  }

  on(tipo, fn) {
    (this.oyentes[tipo] = this.oyentes[tipo] || []).push(fn);
    return this;
  }

  _emitir(tipo, datos) {
    (this.oyentes[tipo] || []).forEach((fn) => {
      try {
        fn(datos);
      } catch (e) {
        console.error("oyente falló", e);
      }
    });
  }

  conectar() {
    this.ws = new WebSocket(this.urlWs);
    this.ws.onopen = () => {
      this.reintentos = 0;
      this._emitir("abierto", {});
      console.log("[bus] conectado", this.urlWs);
    };
    this.ws.onmessage = (ev) => {
      try {
        const m = JSON.parse(ev.data);
        this._emitir(m.tipo, m);
      } catch (e) {
        /* mensaje no JSON: ignorar */
      }
    };
    this.ws.onclose = () => {
      this._emitir("cerrado", {});
      this.reintentos += 1;
      const espera = Math.min(10000, 1000 * this.reintentos);
      setTimeout(() => this.conectar(), espera);
    };
    this.ws.onerror = () => this.ws.close();
    return this;
  }

  enviar(tipo, datos) {
    if (this.ws && this.ws.readyState === WebSocket.OPEN) {
      this.ws.send(JSON.stringify({ tipo, ...datos }));
    }
  }

  reportarEvento(evento) {
    this.enviar("perimeter_event", evento);
  }

  async confirmar911(id, confirmado, operador) {
    const r = await fetch(`${this.urlHttp}/api/911/confirm`, {
      method: "POST",
      headers: { "Content-Type": "application/json" },
      body: JSON.stringify({ id, confirmado, operador: operador || "consola-web" }),
    });
    return r.json();
  }

  async salud() {
    const r = await fetch(`${this.urlHttp}/health`);
    return r.json();
  }
}
window.BusCliente = BusCliente;
