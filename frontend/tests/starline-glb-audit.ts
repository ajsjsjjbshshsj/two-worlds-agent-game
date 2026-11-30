interface AssetDocument {
  extensionsUsed: string[]
  nodes: { mesh?: number }[]
  meshes: { primitives: { mode?: number; indices?: number; attributes: { POSITION: number } }[] }[]
  accessors: { count: number }[]
  bufferViews: { byteOffset?: number; byteLength: number }[]
  textures: { source: number }[]
  images: { bufferView: number; mimeType: string }[]
}

const resolutionExif =
  '4d4d002a00000018000000480000000100000048000000010002011a00050000000100000008011b0005000000010000001000000000'

function check(condition: unknown, message: string): asserts condition {
  if (!condition) throw new Error(message)
}

export function readGlb(bytes: Buffer) {
  check(bytes.length >= 28, 'Truncated GLB')
  check(
    bytes.toString('ascii', 0, 4) === 'glTF' && bytes.readUInt32LE(4) === 2,
    'Invalid GLB header',
  )
  check(bytes.readUInt32LE(8) === bytes.length, 'Invalid GLB length')
  const jsonEnd = 20 + bytes.readUInt32LE(12)
  check(
    jsonEnd + 8 <= bytes.length && bytes.toString('ascii', 16, 20) === 'JSON',
    'Missing JSON chunk',
  )
  check(
    bytes.toString('ascii', jsonEnd + 4, jsonEnd + 8) === 'BIN\0' &&
      jsonEnd + 8 + bytes.readUInt32LE(jsonEnd) === bytes.length,
    'Expected one embedded BIN chunk',
  )
  return {
    gltf: JSON.parse(bytes.toString('utf8', 20, jsonEnd)) as AssetDocument,
    binary: bytes.subarray(jsonEnd + 8),
  }
}

export function rejectPrivateMetadata(value: unknown): void {
  if (Array.isArray(value)) {
    for (const entry of value) rejectPrivateMetadata(entry)
    return
  }
  if (typeof value !== 'object' || !value) return
  for (const [key, nested] of Object.entries(value)) {
    check(!['extras', 'animations', 'uri'].includes(key), `Unexpected GLB field: ${key}`)
    if (key === 'extensions') {
      check(
        Object.keys(nested).every((name) => name === 'KHR_materials_emissive_strength'),
        'Unknown GLB extension metadata',
      )
    }
    rejectPrivateMetadata(nested)
  }
}

function rgbaMipBytes(width: number, height: number) {
  let bytes = 4 * width * height
  while (width > 1 || height > 1) {
    width = Math.max(1, Math.floor(width / 2))
    height = Math.max(1, Math.floor(height / 2))
    bytes += 4 * width * height
  }
  return bytes
}

function inspectPng(bytes: Buffer) {
  check(bytes.subarray(0, 8).toString('hex') === '89504e470d0a1a0a', 'Expected embedded PNG')
  let size: number | undefined
  let ended = false
  for (let offset = 8; offset < bytes.length && !ended; ) {
    check(offset + 12 <= bytes.length, 'Truncated PNG chunk')
    const length = bytes.readUInt32BE(offset)
    const kind = bytes.toString('ascii', offset + 4, offset + 8)
    const end = offset + length + 12
    check(end <= bytes.length, 'Truncated PNG chunk body')
    const data = bytes.subarray(offset + 8, end - 4)
    check(
      ['IHDR', 'IDAT', 'IEND', 'oFFs', 'pHYs', 'eXIf'].includes(kind),
      `Unexpected PNG chunk: ${kind}`,
    )
    if (kind === 'eXIf') check(data.toString('hex') === resolutionExif, 'Unknown PNG EXIF metadata')
    if (kind === 'IHDR') {
      check(offset === 8 && length === 13, 'Invalid PNG header')
      const [width, height] = [data.readUInt32BE(0), data.readUInt32BE(4)]
      check(width > 0 && height > 0, 'Invalid texture dimensions')
      size = rgbaMipBytes(width, height)
    }
    if (kind === 'IEND') ended = end === bytes.length && length === 0
    offset = end
  }
  check(ended && size !== undefined, 'Invalid PNG end or dimensions')
  return size
}

export function inspectStationGlb(bytes: Buffer) {
  const { gltf, binary } = readGlb(bytes)
  rejectPrivateMetadata(gltf)
  check(
    gltf.extensionsUsed.every((name) => name === 'KHR_materials_emissive_strength'),
    'Unsupported GLB extension',
  )
  let triangles = 0
  for (const { mesh } of gltf.nodes) {
    if (mesh === undefined) continue
    const primitives = gltf.meshes[mesh]?.primitives
    check(primitives, 'Missing node mesh')
    for (const primitive of primitives) {
      check((primitive.mode ?? 4) === 4, 'Expected triangle-list mesh')
      const count = gltf.accessors[primitive.indices ?? primitive.attributes.POSITION]?.count
      check(count !== undefined && count > 0 && count % 3 === 0, 'Invalid triangle accessor')
      triangles += count / 3
    }
  }
  const imageSizes = gltf.images.map(({ bufferView, mimeType }) => {
    const view = gltf.bufferViews[bufferView]
    check(mimeType === 'image/png' && view, 'Expected a PNG buffer view')
    const offset = view.byteOffset ?? 0
    check(offset >= 0 && offset + view.byteLength <= binary.length, 'Texture outside BIN chunk')
    return inspectPng(binary.subarray(offset, offset + view.byteLength))
  })
  const textureBytes = gltf.textures.reduce((total, texture) => {
    const size = imageSizes[texture.source]
    check(size, 'Missing decoded texture source')
    // Budget each sampler separately, with room for one linear and one sRGB upload.
    return total + size * 2
  }, 0)
  return { triangles, textureBytes }
}
