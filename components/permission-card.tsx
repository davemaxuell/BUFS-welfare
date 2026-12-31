/** Render the React consent surface inside the private session's existing DOM. */
import { flushSync } from 'react-dom';
import { createRoot, type Root } from 'react-dom/client';
import PermissionGrant from '@/components/ui/permission-grant';

interface Request {
  heading: string;
  description: string;
  scope: string[];
  restrictions: string[];
  duration: string;
  grant: string;
  deny?: string;
  onGrant: () => void;
  onDeny: () => void;
  options?: HTMLElement;
  ko: boolean;
}

class PermissionCard extends HTMLElement {
  private root?: Root;

  show({ heading, grant, deny, ko, options, ...request }: Request) {
    this.root ??= createRoot(this);
    const labels = {
      heading, grant,
      can: ko ? '접근 범위' : 'Access',
      cannot: ko ? '제한 사항' : 'Limits',
      deny: deny ?? (ko ? '거절' : 'Deny'),
    };
    // The sign-in scripts find the heading and lock the action button in this same turn.
    flushSync(() => this.root?.render(
      <PermissionGrant
        {...request}
        aria-label={heading}
        capability={heading}
        grantId="record-connect"
        labels={labels}
      >
        {options && <div data-slot="options" ref={node => {
          // The portal owns these inputs and their checked state across changes of scope.
          if (node && options.parentNode !== node) node.append(options);
        }} />}
      </PermissionGrant>
    ));
  }

  disconnectedCallback() {
    // Moving an open card within the page must not reset its choices.
    queueMicrotask(() => {
      if (!this.isConnected) {
        this.root?.unmount();
        this.root = undefined;
      }
    });
  }
}

customElements.define('bufs-permission', PermissionCard);
