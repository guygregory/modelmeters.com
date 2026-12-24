import { readFileSync, writeFileSync } from 'node:fs';
import { brotliCompressSync, brotliDecompressSync, constants } from 'node:zlib';

// Azure Static Web Apps negotiates the .br copies at the original URLs.
for (const file of ['dist/prices.ndjson', 'dist/prices-github.ndjson']) {
	const original = readFileSync(file);
	const compressed = brotliCompressSync(original, {
		params: { [constants.BROTLI_PARAM_QUALITY]: 6 },
	});
	const output = `${file}.br`;
	writeFileSync(output, compressed);

	if (!brotliDecompressSync(readFileSync(output)).equals(original)) {
		throw new Error(`${output} does not decode to the original pricing data`);
	}
	console.log(`Verified ${output}: ${compressed.length} bytes (${original.length} uncompressed)`);
}
