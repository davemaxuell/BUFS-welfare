# The permission card

31 December 2026. In force.

## Situation

Students agree to different kinds of access before they sign in to e-Class, the library or the student portal. A student can also narrow the request on the portal. The owner chose the [Permission Grant component by Syed Hasnain](https://21st.dev/@syeddhasnainn/components/permission-grant), which uses React, TypeScript and Tailwind CSS.

## Decision

Keep one Python app and one page. Use React only for this permission card. Keep the editable component at `components/ui/permission-grant.tsx` and its connection to the page at `components/permission-card.tsx`. The page still owns the private session. The card shows the request and calls one of two functions. It never receives a password, a session key or a student's records.

Each service describes its own access in Korean and English. Only the student's approval starts the existing sign-in or lookup step. Deny uses the existing close action. The portal keeps its two choices in ordinary form controls so that changing the explanation keeps keyboard focus and the student's selections.

## Consequences

Developers use Node when changing the React component. The [build instructions](../how-to/change-the-permission-card.md) cover the two local assets that travel with the app. The package versions are fixed in `package-lock.json`. The Python app serves both files as it does the [browser display](page-without-a-build-step.md). Starting it still needs no frontend build, second server or remote scripts.

The first private card that needs permission loads the two files together. Public questions and the timetable skip both files. A failed download leaves sign-in closed and offers a retry. The check for an unfinished form in another tab runs after the download, so it also covers forms opened during the wait.

Tailwind scans only the component and its utility classes are scoped to the permission card. We chose this over converting unrelated parts of the page or keeping a separate hand-written copy of the component.
