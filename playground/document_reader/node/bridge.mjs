// One document per process: raw bytes on stdin, one JSON object on stdout, nothing else.
// argv[2] is the JSON options object _kordoc.py chooses (pages, images, maxImages, maxImageBytes, memos, maxOutput).
// Resolves the kordoc pinned by ./package-lock.json (npm ci --omit=optional --ignore-scripts in this folder).
import { parse } from 'kordoc'

const chunks = []
for await (const chunk of process.stdin) chunks.push(chunk)
const { maxOutput = 64 * 1024 * 1024, ...caller } = JSON.parse(process.argv[2] ?? '{}')

const fail = (code, error) => ({ success: false, code, error })
let out
try {
	const result = await parse(Buffer.concat(chunks), {
		...caller,
		ocr: false, // default 'auto' runs OCR whenever a model is cached; reading images is another block
		hancomFallback: false, // default true drives Hancom Office over COM on Windows
		formulaOcr: false,
		charts: true, // chart values come out as tables: text, not pictures
		removeHeaderFooter: false, // default drops repeated lines, such as a footer that carries a date or a phone number
	})
	// Block imageData is a Uint8Array that JSON.stringify writes as {"0":255,"1":216,...}: about 15x the bytes.
	// result.images carries each picture once (same Uint8Array problem), keyed by the filename the block text names.
	const strip = (blocks) => {
		for (const b of blocks ?? []) {
			delete b.imageData
			for (const row of b.table?.cells ?? []) for (const cell of row) strip(cell.blocks)
		}
	}
	if (result.success) {
		strip(result.blocks)
		for (const img of result.images ?? []) img.data = Buffer.from(img.data).toString('base64')
		delete result.markdown // Python renders from blocks; markdown and pages[] would triple the pipe
		delete result.pages
	}
	out = JSON.stringify(result)
	if (out.length > maxOutput) out = JSON.stringify(fail('OUTPUT_TOO_LARGE', `the result is over ${maxOutput} bytes`))
} catch (e) {
	out = JSON.stringify(fail('PARSE_ERROR', String(e?.message ?? e).slice(0, 300)))
}
process.stdout.write(out)
