# intercaller
Manifest-driven foreign function interface for INTERCAL and MCP

The bundled AgentOps and LCD/Sound manifests and session examples use
`/REVIEW_REQUIRED/bin/` placeholders. Copy them into a local configuration,
replace each executable with its reviewed absolute path, and generate grants
for the resulting configuration before use. The Watchtower endpoint example
also requires an approved URL and private credential-file path.

### Local compiler and IDE

See [synthetic compiler autoload](docs/compiler-autoload.md) and [local IDE](docs/local-ide.md).

### Experimental browser WebAssembly work

The initial source release does not distribute browser compiler binaries,
prebuilt WASI libraries, sysroots, SDK archives or a hosted browser IDE.
Native/local IDE development is independent of that experiment. The source-only [WASM experiment](wasm/README.md) remains experimental pending reproducible toolchain
provenance, distribution notices, corresponding-source review and browser
acceptance. No site-specific configuration or credentials are provided.

### License

See [LICENSING.md](LICENSING.md) and [LICENSE](LICENSE) for project and third-party terms.

For native builds and browser rehearsals see [disposable build workspaces](docs/build-workspaces.md).
