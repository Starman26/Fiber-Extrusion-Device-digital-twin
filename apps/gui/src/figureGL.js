// WebGL drawing of the process figure: a pearly sphere on a transparent canvas, wrinkled in three regions.
// With a second canvas on top, the digital twin of a machine run is drawn as translucent contour lines.
const VERTEX = `
attribute vec3 position;
uniform float uTime, uThermal, uWinding, uDiameter, uAspect;
varying vec3 vNormal;
varying float vFold;

vec3 hash(vec3 p) {
  p = vec3(dot(p, vec3(127.1, 311.7, 74.7)), dot(p, vec3(269.5, 183.3, 246.1)), dot(p, vec3(113.5, 271.9, 124.6)));
  return -1.0 + 2.0 * fract(sin(p) * 43758.5453);
}

float noise(vec3 p) {
  vec3 i = floor(p);
  vec3 f = fract(p);
  vec3 u = f * f * f * (f * (f * 6.0 - 15.0) + 10.0);
  float a = dot(hash(i), f), b = dot(hash(i + vec3(1, 0, 0)), f - vec3(1, 0, 0));
  float c = dot(hash(i + vec3(0, 1, 0)), f - vec3(0, 1, 0)), d = dot(hash(i + vec3(1, 1, 0)), f - vec3(1, 1, 0));
  float e = dot(hash(i + vec3(0, 0, 1)), f - vec3(0, 0, 1)), g = dot(hash(i + vec3(1, 0, 1)), f - vec3(1, 0, 1));
  float h = dot(hash(i + vec3(0, 1, 1)), f - vec3(0, 1, 1)), k = dot(hash(i + vec3(1, 1, 1)), f - vec3(1, 1, 1));
  return mix(mix(mix(a, b, u.x), mix(c, d, u.x), u.y), mix(mix(e, g, u.x), mix(h, k, u.x), u.y), u.z);
}

float region(vec3 p, vec3 centre) {
  return smoothstep(0.15, 0.95, dot(p, normalize(centre)));
}

// radius of the surface in direction p
float surface(vec3 p, out float fold) {
  vec3 drift = vec3(0.0, uTime * 0.35, uTime * 0.2);
  vec3 warp = vec3(noise(p * 1.6 + drift), noise(p * 1.6 + 5.2 - drift), noise(p * 1.6 + 9.1 + drift.zxy));
  vec3 q = p * 1.9 + 1.2 * warp;
  fold = noise(q + drift) + 0.18 * noise(q * 2.1 - drift);
  float worst = max(uThermal, max(uWinding, uDiameter));
  float amount = 0.12 * worst
    + uThermal * region(p, vec3(0.0, 1.0, 0.45))
    + uWinding * region(p, vec3(-0.9, -0.55, 0.45))
    + uDiameter * region(p, vec3(0.9, -0.55, 0.45));
  float breath = 0.012 * noise(p * 1.4 + drift * 1.5);
  return 1.0 + breath + 0.32 * min(amount, 1.0) * fold;
}

void main() {
  vec3 p = normalize(position);
  vec3 side = normalize(cross(p, abs(p.y) > 0.9 ? vec3(1, 0, 0) : vec3(0, 1, 0)));
  vec3 up = cross(side, p);
  float fold, unused;
  float r = surface(p, fold);
  vec3 here = p * r;
  vec3 p1 = normalize(p + side * 0.012);
  vec3 p2 = normalize(p + up * 0.012);
  vec3 n = normalize(cross(p1 * surface(p1, unused) - here, p2 * surface(p2, unused) - here));
  vNormal = dot(n, p) < 0.0 ? -n : n;
  vFold = fold;
  float depth = 3.6 - here.z;
  vec2 screen = here.xy * 2.3 / depth;
  screen.x /= max(uAspect, 1.0);
  screen.y *= min(uAspect, 1.0);
  gl_Position = vec4(screen, -here.z * 0.4, 1.0);
}
`

const FRAGMENT = `
precision highp float;
uniform float uHeat, uAlive, uCalm;
varying vec3 vNormal;
varying float vFold;

// colour of a temperature: cool blue, violet, pink, coral
vec3 tint(float t) {
  t = clamp(t, 0.0, 1.0) * 3.0;
  vec3 a = vec3(0.50, 0.78, 1.00), b = vec3(0.70, 0.60, 1.00), c = vec3(1.00, 0.55, 0.80), d = vec3(1.00, 0.60, 0.38);
  return t < 1.0 ? mix(a, b, t) : t < 2.0 ? mix(b, c, t - 1.0) : mix(c, d, t - 2.0);
}

void main() {
  vec3 n = normalize(vNormal);
  vec3 view = vec3(0, 0, 1);
  float rim = pow(1.0 - clamp(dot(n, view), 0.0, 1.0), 1.4);
  vec3 left = normalize(vec3(-0.8, 0.55, 0.55)), right = normalize(vec3(0.85, -0.15, 0.4));
  vec3 base = tint(uHeat + 0.14 * n.y + 0.12 * vFold);
  vec3 colour = mix(base, vec3(1.0), 0.45);
  // pearl film: cyan, lilac and pink that slide with the angle of the surface
  vec3 film = 0.62 + 0.38 * cos(6.2832 * (vec3(0.0, 0.33, 0.67) + 0.55 * n.x - 0.4 * n.y + 0.35 * vFold + 0.15));
  colour = mix(colour, film, 0.22 + 0.3 * rim);
  colour = mix(colour, vec3(0.55, 0.95, 0.96), 0.55 * pow(max(dot(n, left), 0.0), 3.0) * (0.4 + rim));
  colour = mix(colour, tint(uHeat + 0.34), 0.75 * max(dot(n, right), 0.0) * (0.3 + rim));
  float light = 0.84 + 0.22 * max(dot(n, normalize(vec3(-0.35, 0.8, 0.6))), 0.0);
  colour *= light + 0.12 * min(vFold, 0.0) * (1.0 - uCalm);
  colour = mix(colour, base, 0.4 * rim);
  float gloss = pow(max(dot(reflect(-left, n), view), 0.0), mix(14.0, 50.0, uCalm));
  colour += vec3(0.3) * gloss;
  float grey = dot(colour, vec3(0.299, 0.587, 0.114));
  colour = mix(mix(vec3(grey), vec3(0.96), 0.65), colour, uAlive);
  gl_FragColor = vec4(colour, 1.0);
}
`

const COLUMNS = 180
const ROWS = 140

function sphere() {
  const position = new Float32Array((COLUMNS + 1) * (ROWS + 1) * 3)
  let k = 0
  for (let j = 0; j <= ROWS; j++) {
    const phi = (Math.PI * j) / ROWS
    for (let i = 0; i <= COLUMNS; i++) {
      const theta = (2 * Math.PI * i) / COLUMNS
      position[k++] = Math.sin(phi) * Math.cos(theta)
      position[k++] = Math.cos(phi)
      position[k++] = Math.sin(phi) * Math.sin(theta)
    }
  }
  const index = new Uint16Array(COLUMNS * ROWS * 6)
  k = 0
  for (let j = 0; j < ROWS; j++) {
    for (let i = 0; i < COLUMNS; i++) {
      const a = j * (COLUMNS + 1) + i
      const b = a + COLUMNS + 1
      index.set([a, b, a + 1, a + 1, b, b + 1], k)
      k += 6
    }
  }
  return { position, index }
}

function compile(gl, type, source) {
  const shader = gl.createShader(type)
  gl.shaderSource(shader, source)
  gl.compileShader(shader)
  if (!gl.getShaderParameter(shader, gl.COMPILE_STATUS)) throw new Error(gl.getShaderInfoLog(shader))
  return shader
}

// the same region directions as the shader, for the line figure
const CENTRES = Object.entries({ thermal: [0, 1, 0.45], winding: [-0.9, -0.55, 0.45], diameter: [0.9, -0.55, 0.45] })
  .map(([key, centre]) => [key, centre.map((v) => v / Math.hypot(...centre))])
const SILHOUETTE = 0.665 // radius of the resting sphere on screen, as a share of half the smaller side
const RINGS = [[1, 0.6, 0], [0.8, 0.24, 1.3], [0.57, 0.15, 2.6]] // size, opacity, phase
const POINTS = 360

const smoothstep = (a, b, x) => {
  const t = Math.min(1, Math.max(0, (x - a) / (b - a)))
  return t * t * (3 - 2 * t)
}

function drawLines(context, width, height, state, time, scale) {
  const unit = (SILHOUETTE * Math.min(width, height)) / 2
  const worst = Math.max(state.thermal, state.winding, state.diameter)
  context.lineWidth = 1.3 * scale
  for (const [size, opacity, phase] of RINGS) {
    context.beginPath()
    for (let i = 0; i < POINTS; i++) {
      const a = (2 * Math.PI * i) / POINTS
      const p = [0.961 * Math.cos(a), 0.961 * Math.sin(a), 0.278]
      let amount = 0.12 * worst
      for (const [key, c] of CENTRES) amount += state[key] * smoothstep(0.15, 0.95, p[0] * c[0] + p[1] * c[1] + p[2] * c[2])
      const fold = 0.3 * Math.sin(7 * a + 1.9 * time + phase) + 0.2 * Math.sin(11 * a - 1.4 * time + 2 * phase) + 0.12 * Math.sin(17 * a + 2.3 * time)
      const r = unit * size * (1 + 0.32 * Math.min(amount, 1) * fold + 0.008 * Math.sin(3 * a + time + phase))
      context.lineTo(width / 2 + r * Math.cos(a), height / 2 - r * Math.sin(a))
    }
    context.closePath()
    context.strokeStyle = `rgba(44, 34, 84, ${opacity})`
    context.stroke()
  }
}

/** Starts drawing on `canvas`, easing toward whatever `target()` returns. Returns a function that stops it.
 * `lines`: canvas on top and `lineTarget()`, the levels of the line figure or null to leave it empty. */
export function drawFigure(canvas, target, lines = null, lineTarget = () => null) {
  const gl = canvas.getContext('webgl', { antialias: true, alpha: true })
  if (!gl) throw new Error('WebGL is not available')
  const program = gl.createProgram()
  const shaders = [compile(gl, gl.VERTEX_SHADER, VERTEX), compile(gl, gl.FRAGMENT_SHADER, FRAGMENT)]
  for (const shader of shaders) gl.attachShader(program, shader)
  gl.linkProgram(program)
  if (!gl.getProgramParameter(program, gl.LINK_STATUS)) throw new Error(gl.getProgramInfoLog(program))
  gl.useProgram(program)

  const { position, index } = sphere()
  const buffers = [gl.createBuffer(), gl.createBuffer()]
  gl.bindBuffer(gl.ARRAY_BUFFER, buffers[0])
  gl.bufferData(gl.ARRAY_BUFFER, position, gl.STATIC_DRAW)
  gl.bindBuffer(gl.ELEMENT_ARRAY_BUFFER, buffers[1])
  gl.bufferData(gl.ELEMENT_ARRAY_BUFFER, index, gl.STATIC_DRAW)
  const location = gl.getAttribLocation(program, 'position')
  gl.enableVertexAttribArray(location)
  gl.vertexAttribPointer(location, 3, gl.FLOAT, false, 0, 0)
  gl.enable(gl.DEPTH_TEST)

  const uniform = Object.fromEntries(['uTime', 'uThermal', 'uWinding', 'uDiameter', 'uAspect', 'uHeat', 'uAlive', 'uCalm']
    .map((name) => [name, gl.getUniformLocation(program, name)]))
  const shown = { ...target() }
  const context = lines?.getContext('2d')
  let ghost = null
  let ghostTime = 0
  let time = 0
  let last = performance.now()
  let frame = 0

  const draw = (now) => {
    frame = requestAnimationFrame(draw)
    const step = Math.min(0.1, (now - last) / 1000)
    last = now
    const goal = target()
    const ease = 1 - Math.exp(-step * 1.8)
    for (const key of Object.keys(goal)) shown[key] += (goal[key] - shown[key]) * ease
    const worst = Math.max(shown.thermal, shown.winding, shown.diameter)
    time += step * (0.25 + 0.9 * worst) // a disturbed surface also moves faster

    const scale = Math.min(window.devicePixelRatio || 1, 1.5)
    const width = Math.round(canvas.clientWidth * scale)
    const height = Math.round(canvas.clientHeight * scale)
    if (!width || !height) return
    if (canvas.width !== width || canvas.height !== height) {
      canvas.width = width
      canvas.height = height
    }
    gl.viewport(0, 0, width, height)
    gl.clearColor(0, 0, 0, 0)
    gl.clear(gl.COLOR_BUFFER_BIT | gl.DEPTH_BUFFER_BIT)
    gl.uniform1f(uniform.uTime, time)
    gl.uniform1f(uniform.uThermal, shown.thermal)
    gl.uniform1f(uniform.uWinding, shown.winding)
    gl.uniform1f(uniform.uDiameter, shown.diameter)
    gl.uniform1f(uniform.uHeat, shown.heat)
    gl.uniform1f(uniform.uAlive, shown.alive)
    gl.uniform1f(uniform.uCalm, 1 - worst)
    gl.uniform1f(uniform.uAspect, width / height)
    gl.drawElements(gl.TRIANGLES, index.length, gl.UNSIGNED_SHORT, 0)

    if (!context) return
    if (lines.width !== width || lines.height !== height) {
      lines.width = width
      lines.height = height
    }
    context.clearRect(0, 0, width, height)
    const levels = lineTarget()
    if (!levels) { ghost = null; return }
    ghost = ghost || { ...levels }
    for (const key of Object.keys(levels)) ghost[key] += (levels[key] - ghost[key]) * ease
    ghostTime += step * (0.25 + 0.9 * Math.max(ghost.thermal, ghost.winding, ghost.diameter))
    drawLines(context, width, height, ghost, ghostTime, scale)
  }
  frame = requestAnimationFrame(draw)

  return () => {
    cancelAnimationFrame(frame)
    for (const buffer of buffers) gl.deleteBuffer(buffer)
    for (const shader of shaders) gl.deleteShader(shader)
    gl.deleteProgram(program)
  }
}
