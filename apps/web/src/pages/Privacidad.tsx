import { BackLink } from "../BackLink"
export function Privacidad() {
  return (
    <main className="shell">
      <BackLink>Volver</BackLink>
      <h1>Aviso de privacidad</h1>
      <p className="lede">
        Aviso de demostración de TuWebMX Menús. Describe cómo se tratan los datos en esta versión de prueba.
      </p>

      <section className="stack">
        <h2>Responsable</h2>
        <p>
          TuWebMX Menús es operado por el equipo de TuWebMX con fines de demostración y prueba del producto.
          Este aviso aplica al flujo de publicación de menús, pedidos y cobro con CoDi que se muestra en la demo.
        </p>
      </section>

      <section className="stack">
        <h2>Finalidad de los datos</h2>
        <p>
          Los datos personales y del negocio se recaban únicamente para permitir que un restaurante publique su carta,
          reciba pedidos sin que el comensal cree una cuenta, confirme pagos y gestione pedidos en cocina.
          No usamos la información para publicidad ni perfiles comerciales ajenos al servicio.
        </p>
      </section>

      <section className="stack">
        <h2>Datos del restaurante</h2>
        <p>
          Para operar el negocio en la plataforma guardamos datos de identificación del establecimiento,
          información de contacto y, cuando el restaurante la registra, la CLABE interbancaria asociada al cobro.
          La CLABE se utiliza exclusivamente para vincular y confirmar los pagos CoDi del establecimiento.
        </p>
      </section>

      <section className="stack">
        <h2>Comensales sin cuenta</h2>
        <p>
          El cliente que hace un pedido no necesita registrarse ni mantener una cuenta.
          Solo se conserva lo mínimo para procesar ese pedido: artículos elegidos, total, estado del pago y un
          número de pedido que sirve para seguimiento entre cocina y comensal.
        </p>
      </section>

      <section className="stack">
        <h2>Teléfono y CoDi</h2>
        <p>
          Si el comensal indica un número telefónico de diez dígitos, ese dato se usa únicamente para enviar
          la notificación push de CoDi relacionada con el pago del pedido. No se emplea para mensajes
          promocionales ni para contacto comercial no solicitado.
        </p>
      </section>

      <section className="stack">
        <h2>Fotos del menú e inteligencia artificial</h2>
        <p>
          Las fotografías de la carta que sube el restaurante se procesan en el servidor de la demo.
          Solo cuando hay configurada una clave de OpenRouter, esas imágenes se envían a un modelo de terceros
          para extraer nombres, descripciones y precios del borrador del menú. Sin esa clave, no se realiza
          ese envío externo.
        </p>
      </section>

      <section className="stack">
        <h2>No venta de datos</h2>
        <p>
          No vendemos ni cedemos datos personales a terceros con fines comerciales. Los proveedores técnicos
          que intervienen (por ejemplo, el procesamiento de pago o el modelo de extracción de menú, cuando aplica)
          actúan solo para prestar el servicio solicitado.
        </p>
      </section>

      <section className="stack">
        <h2>Cookies</h2>
        <p>
          Utilizamos una cookie técnica de sesión para mantener la sesión del negocio autenticado mientras usa
          el panel. No empleamos cookies de rastreo publicitario en esta demo.
        </p>
      </section>

      <section className="stack">
        <h2>Derechos ARCO</h2>
        <p>
          Puedes solicitar acceso, rectificación o supresión de tus datos escribiendo a{" "}
          <a href="mailto:contacto@tuwebmx.com">contacto@tuwebmx.com</a>. Responderemos conforme a la normativa
          aplicable en la medida en que corresponda a esta demostración.
        </p>
      </section>

      <p>
        <em>Este documento es un aviso de privacidad de demostración; el texto definitivo para producción
        puede variar según el despliegue formal del producto.</em>
      </p>
    </main>
  )
}