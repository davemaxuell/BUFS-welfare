# Change the permission card

The student sees this card before e-Class, the library or the student portal uses their account. The page supplies the service name, purpose, access, limits, duration and two actions. The [decision](../decisions/permission-card.md) explains why this component has a build step.

## Files and paths

| File or folder | Purpose |
| --- | --- |
| `app/frontend/components/` | Shared parts of the existing page |
| `app/frontend/styles/tokens.css` and `app/frontend/styles/app.css` | Shared colours, type, spacing, themes and buttons |
| `components/ui/permission-grant.tsx` | Reusable [Permission Grant](https://21st.dev/@syeddhasnainn/components/permission-grant) by Syed Hasnain, adapted for the app |
| `components/demo.tsx` | The example with repository access. Students never see the example. |
| `components/permission-card.tsx` | Connects the React component to the private cards |
| `components/permission-grant.css` | Tailwind source and the link to the page colours |
| `components.json` and `tsconfig.json` | shadcn paths and TypeScript settings |
| `scripts/build-permission-grant.mjs` | Builds the two assets for the page and collects their licences |

In this project `@` starts at the repository root. The [shadcn configuration](https://ui.shadcn.com/docs/components-json) maps `@/components/ui` to `components/ui/`. Keep that folder for reusable React components. The demo and the app can then use the same import, and the CLI knows where to place a component. Plain scripts still go under `app/frontend/`.

## Build and check

To change the React code, use Node 22.18 or later with npm. Run these commands in the repository root.

```sh
npm ci
npm run build:permission
uv run pytest tests/architecture
uv run pytest tests/e2e/eclass tests/e2e/library tests/e2e/student_portal -m "not docker"
```

The build checks TypeScript, bundles React with esbuild and compiles the [Tailwind utilities](https://tailwindcss.com/docs/installation/tailwind-cli). Commit `app/frontend/components/sign_in/permission-grant.js`, `app/frontend/components/sign_in/permission-grant.css` and `app/frontend/components/sign_in/permission-grant.LICENSE.txt` with their sources. Edit the sources and rebuild to change them.

To reuse the component in a new React project, run the [shadcn CLI](https://ui.shadcn.com/docs/installation/vite) in an empty project directory. Choose Vite and TypeScript. This repository already has its configuration.

```sh
npx shadcn@latest init -t vite
```

From the new React project, install the component packages and any missing development tools.

```sh
npm install cn @base-ui/react @solar-icons/react class-variance-authority lucide-react
npm install -D typescript @types/react @types/react-dom tailwindcss @tailwindcss/cli
```

Copy the component, its MIT licence in `components/ui/permission-grant.LICENSE.txt` and the demo to their matching paths. The component works without a context provider or a photo. Its icons are local SVGs. The clock, key and cross come from [Solar Icons by 480 Design](https://www.figma.com/community/file/1166831539721848736) under [CC BY 4.0](https://creativecommons.org/licenses/by/4.0/). The check mark comes from [Lucide](https://lucide.dev/icons/check). Supply `onGrant` and `onDeny` before using it for a real permission. The app keeps the choice in the open session and asks again on the next request.
