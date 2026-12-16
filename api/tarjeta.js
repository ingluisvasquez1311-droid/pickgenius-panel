import { ImageResponse } from '@vercel/og';

export const config = {
  runtime: 'edge',
};

export default function handler(req) {
  const { searchParams } = new URL(req.url);

  const modo = (searchParams.get('modo') || 'partido').toLowerCase(); // 'jugador' | 'partido'
  const liga = searchParams.get('liga') || 'PICKGENIUS F10';
  const hora = searchParams.get('hora') || '';
  const partido = searchParams.get('partido') || 'Equipo A vs Equipo B';
  const pick = searchParams.get('pick') || 'Más de 11.5 Rebotes';
  const cuota = searchParams.get('cuota') || '1.75';
  const stake = searchParams.get('stake') || '0.5u';
  const proy = searchParams.get('proy') || '';

  // Recursos gráficos
  const jugador = searchParams.get('jugador') || '';
  const foto = searchParams.get('foto') || ''; // Ej: headshot PNG de ESPN
  const logo1 = searchParams.get('logo1') || '';
  const logo2 = searchParams.get('logo2') || '';
  const color1 = searchParams.get('color1') || '#1d4ed8';
  const color2 = searchParams.get('color2') || '#0f172a';

  const esJugador = modo === 'jugador' && Boolean(foto);

  return new ImageResponse(
    {
      type: 'div',
      props: {
        style: {
          width: '1200px',
          height: '630px',
          display: 'flex',
          flexDirection: 'column',
          justifyContent: 'space-between',
          padding: '44px 52px',
          background: `linear-gradient(135deg, ${color1} 0%, #0b1120 48%, ${color2} 100%)`,
          color: '#f8fafc',
          fontFamily: 'sans-serif',
        },
        children: [
          // CABECERA
          {
            type: 'div',
            props: {
              style: { display: 'flex', justifyContent: 'space-between', alignItems: 'center' },
              children: [
                {
                  type: 'div',
                  props: {
                    style: {
                      display: 'flex',
                      alignItems: 'center',
                      gap: '14px',
                      background: 'rgba(15, 23, 42, 0.72)',
                      padding: '10px 22px',
                      borderRadius: '999px',
                      border: '1px solid rgba(255,255,255,0.18)',
                      fontSize: '24px',
                      fontWeight: 700,
                      letterSpacing: '1px',
                    },
                    children: `⚡ PICKGENIUS  •  ${liga.toUpperCase()}`,
                  },
                },
                {
                  type: 'div',
                  props: {
                    style: {
                      fontSize: '24px',
                      fontWeight: 600,
                      color: '#cbd5e1',
                      background: 'rgba(15, 23, 42, 0.65)',
                      padding: '10px 20px',
                      borderRadius: '999px',
                    },
                    children: hora ? `🕒 ${hora} COT` : 'AUDITADO F10',
                  },
                },
              ],
            },
          },

          // CUERPO PRINCIPAL (MODO JUGADOR vs MODO PARTIDO)
          esJugador
            ? {
                type: 'div',
                props: {
                  style: { display: 'flex', alignItems: 'center', justifyContent: 'space-between', gap: '36px' },
                  children: [
                    // Foto del jugador + escudo
                    {
                      type: 'div',
                      props: {
                        style: {
                          display: 'flex',
                          alignItems: 'flex-end',
                          justifyContent: 'center',
                          position: 'relative',
                          width: '360px',
                          height: '330px',
                          background: 'rgba(15, 23, 42, 0.55)',
                          borderRadius: '28px',
                          border: '2px solid rgba(255,255,255,0.15)',
                          overflow: 'hidden',
                        },
                        children: [
                          {
                            type: 'img',
                            props: {
                              src: foto,
                              width: 340,
                              height: 310,
                              style: { objectFit: 'contain' },
                            },
                          },
                          logo1
                            ? {
                                type: 'img',
                                props: {
                                  src: logo1,
                                  width: 78,
                                  height: 78,
                                  style: { position: 'absolute', top: '16px', right: '16px' },
                                },
                              }
                            : null,
                        ].filter(Boolean),
                      },
                    },
                    // Datos del prop
                    {
                      type: 'div',
                      props: {
                        style: { display: 'flex', flexDirection: 'column', flex: 1, gap: '16px' },
                        children: [
                          {
                            type: 'div',
                            props: {
                              style: { fontSize: '46px', fontWeight: 800, lineHeight: 1.1 },
                              children: jugador || partido,
                            },
                          },
                          {
                            type: 'div',
                            props: {
                              style: { fontSize: '26px', color: '#cbd5e1', fontWeight: 500 },
                              children: partido,
                            },
                          },
                          {
                            type: 'div',
                            props: {
                              style: {
                                display: 'flex',
                                background: 'rgba(16, 185, 129, 0.18)',
                                border: '2px solid #10b981',
                                borderRadius: '18px',
                                padding: '18px 26px',
                                fontSize: '36px',
                                fontWeight: 800,
                                color: '#6ee7b7',
                              },
                              children: `🎯 ${pick}`,
                            },
                          },
                        ],
                      },
                    },
                  ],
                },
              }
            : {
                type: 'div',
                props: {
                  style: {
                    display: 'flex',
                    flexDirection: 'column',
                    alignItems: 'center',
                    gap: '22px',
                  },
                  children: [
                    // Escudos enfrentados
                    {
                      type: 'div',
                      props: {
                        style: { display: 'flex', alignItems: 'center', gap: '48px' },
                        children: [
                          logo1
                            ? { type: 'img', props: { src: logo1, width: 150, height: 150, style: { objectFit: 'contain' } } }
                            : null,
                          {
                            type: 'div',
                            props: { style: { fontSize: '40px', fontWeight: 900, color: '#94a3b8' }, children: 'VS' },
                          },
                          logo2
                            ? { type: 'img', props: { src: logo2, width: 150, height: 150, style: { objectFit: 'contain' } } }
                            : null,
                        ].filter(Boolean),
                      },
                    },
                    {
                      type: 'div',
                      props: {
                        style: { fontSize: '38px', fontWeight: 800, textAlign: 'center' },
                        children: partido,
                      },
                    },
                    {
                      type: 'div',
                      props: {
                        style: {
                          display: 'flex',
                          background: 'rgba(16, 185, 129, 0.18)',
                          border: '2px solid #10b981',
                          borderRadius: '18px',
                          padding: '14px 32px',
                          fontSize: '34px',
                          fontWeight: 800,
                          color: '#6ee7b7',
                        },
                        children: `🎯 ${pick}`,
                      },
                    },
                  ],
                },
              },

          // PIE DE TARJETA (CUOTA, STAKE Y PROYECCIÓN F9)
          {
            type: 'div',
            props: {
              style: {
                display: 'flex',
                justifyContent: 'space-between',
                alignItems: 'center',
                background: 'rgba(15, 23, 42, 0.82)',
                borderRadius: '20px',
                padding: '18px 32px',
                border: '1px solid rgba(255,255,255,0.14)',
              },
              children: [
                {
                  type: 'div',
                  props: { style: { fontSize: '30px', fontWeight: 800, color: '#facc15' }, children: `CUOTA @ ${cuota}` },
                },
                {
                  type: 'div',
                  props: { style: { fontSize: '28px', fontWeight: 700, color: '#38bdf8' }, children: `STAKE: ${stake}` },
                },
                {
                  type: 'div',
                  props: { style: { fontSize: '24px', fontWeight: 600, color: '#cbd5e1' }, children: proy ? `📊 ${proy}` : '✅ Betano COP' },
                },
              ],
            },
          },
        ],
      },
    },
    { width: 1200, height: 630 }
  );
}
