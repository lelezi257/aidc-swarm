/**
 * SessionSidebar Component
 *
 * Redesigned sidebar with logo and navigation.
 */

import { useCallback, type ReactNode } from 'react';
import { Plus as PlusIcon } from 'lucide-react';
import { useTranslation } from 'react-i18next';
import './SessionSidebar.css';
type NavItem = {key:string; label:string; icon:ReactNode};
type SessionSidebarProps = {
  activeNav:string; onNavigate:(key:string)=>void; onNewSession?:()=>void;
  applicationPlugins:NavItem[]; footer?:ReactNode; logo:ReactNode; open:boolean; showNewSession?:boolean;
};
export function SessionSidebar({
  activeNav,
  onNavigate,
  onNewSession,
  showNewSession = true,
  applicationPlugins, footer, logo, open,
}: SessionSidebarProps) {
  const { t } = useTranslation();

  const handleNewSession = useCallback(() => {

    if (onNewSession) {
      onNewSession();
    }
  }, [onNavigate, onNewSession]);

  const handleNavClick = (nav: string) => {
    onNavigate(nav);
  };

  return (
    <aside className={"sidebar sidebar--icon-rail"+(open?" expanded":"")} aria-label="主导航" data-testid="session-sidebar-rail">
      <div className="icon-rail-logo" data-testid="session-sidebar-logo">
        {logo}
      </div>

      {showNewSession && (
        <button
          className="icon-rail-nav-item"
          onClick={handleNewSession} aria-label="发起运维任务"
          data-testid="session-sidebar-new-session-button"
        >
          <span className="icon-rail-nav-item__icon">
            <PlusIcon aria-hidden width="16" height="16" />
          </span>
          <span className="icon-rail-nav-item__label">{t('aidc.newCase')}</span>
        </button>
      )}

      {applicationPlugins.map((item) => (
        <button
          key={item.key}
          className={`icon-rail-nav-item${activeNav === item.key ? ' icon-rail-nav-item--active' : ''}`}
          onClick={() => handleNavClick(item.key)}
          data-testid={"aidc-nav-"+item.key} aria-current={activeNav===item.key?"page":undefined}
          data-variant={item.key}
          data-model-setup-guide-target={item.key === 'settings' ? 'settings' : undefined}
        >
          <span className="icon-rail-nav-item__icon">{item.icon}</span>
          <span
            className={`icon-rail-nav-item__label${item.key === 'personalContext' ? ' icon-rail-nav-item__label--multiline' : ''}`}
          >
            {item.label}
          </span>
        </button>
      ))}

      <div className="icon-rail-spacer" />
      {footer}
    </aside>
  );
}
