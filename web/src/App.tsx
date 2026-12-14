import AppShell from './components/AppShell';
import ReviewScreen from './containers/ReviewScreen';
import QueueScreen from './containers/QueueScreen';
import ReportScreen from './containers/ReportScreen';
import SettingsScreen from './containers/SettingsScreen';
import StartScreen from './containers/StartScreen';
import { CapabilitiesProvider } from './hooks/useCapabilities';
import { useProject } from './hooks/useProject';
import { useRoute } from './hooks/useRoute';
import { useServer } from './hooks/useServer';
import { SettingsProvider } from './hooks/useSettings';
import { projectOf } from './utils/route';

const Screens = () => {
  const { route, go } = useRoute();
  const project = projectOf(route);
  const info = useProject(project);
  const server = useServer();
  return (
    <CapabilitiesProvider value={server.data?.capabilities}>
    <AppShell route={route} projectId={project} projectName={info.data?.name ?? null} development={server.data?.development ?? null}>
      {route.screen === 'start' ? <StartScreen go={go} /> : null}
      {route.screen === 'queue' ? <QueueScreen project={route.project} /> : null}
      {route.screen === 'review' ? (
        <ReviewScreen
          project={route.project}
          section={route.section}
          layer={route.layer}
          onNavigate={(hash) => {
            window.location.hash = hash.slice(1);
          }}
        />
      ) : null}
      {route.screen === 'report' ? <ReportScreen project={route.project} /> : null}
      {route.screen === 'settings' ? <SettingsScreen /> : null}
    </AppShell>
    </CapabilitiesProvider>
  );
};

const Root = () => {
  const { route } = useRoute();
  return (
    <SettingsProvider project={projectOf(route)}>
      <Screens />
    </SettingsProvider>
  );
};

export default Root;
