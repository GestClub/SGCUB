import { createBrowserRouter, Navigate } from 'react-router-dom'
import FullPageLoader from './components/shared/FullPageLoader'
import MainLayout from './layouts/MainLayout'
import AdminLayout from './layouts/AdminLayout'
import ProtectedRoute from './auth/ProtectedRoute'
import Login from './pages/Login'

import { CHANGE_PASSWORD_PATH } from './auth/paths'
import { EMAIL_PATH } from './components/comunicaciones/emailRoutes'
import { NEW_NOTICE_PATH } from './components/comunicaciones/newNotice'
import LegacyNotificationRedirect from './components/comunicaciones/LegacyNotificationRedirect'

const lazyPage = (load) => async () => ({ Component: (await load()).default })

export const router = createBrowserRouter([
  {
    path: '/login',
    element: <Login />,
  },
  {
    element: <ProtectedRoute />,
    hydrateFallbackElement: <FullPageLoader text="Cargando..." />,
    children: [
      {
        path: CHANGE_PASSWORD_PATH,
        lazy: lazyPage(() => import('./pages/ChangePassword')),
      },
      {
        path: '/',
        element: <MainLayout />,
        children: [
          {
            index: true,
            lazy: lazyPage(() => import('./pages/Principal')),
          },
          {
            path: 'padron',
            children: [
              {
                index: true,
                element: <Navigate to="socios" replace />,
              },
              {
                path: 'socios',
                lazy: lazyPage(() => import('./pages/Socios')),
              },
              {
                path: 'socios/nuevo',
                lazy: lazyPage(() => import('./pages/SocioForm')),
              },
              {
                path: 'socios/:id',
                lazy: lazyPage(() => import('./pages/SocioDetail')),
              },
              {
                path: 'socios/:id/editar',
                lazy: lazyPage(() => import('./pages/SocioForm')),
              },
              {
                path: 'jugadores',
                lazy: lazyPage(() => import('./pages/Jugadores')),
              },
              {
                path: 'jugadores/nuevo',
                lazy: lazyPage(() => import('./pages/JugadorForm')),
              },
              {
                path: 'jugadores/:id',
                lazy: lazyPage(() => import('./pages/JugadorDetail')),
              },
              {
                path: 'jugadores/:id/editar',
                lazy: lazyPage(() => import('./pages/JugadorForm')),
              },
              {
                path: 'categorias',
                lazy: lazyPage(() => import('./pages/Categorias')),
              },
              {
                path: 'docentes',
                lazy: lazyPage(() => import('./pages/Docentes')),
              },
              {
                path: 'docentes/nuevo',
                lazy: lazyPage(() => import('./pages/DocenteForm')),
              },
              {
                path: 'docentes/:id',
                lazy: lazyPage(() => import('./pages/DocenteDetail')),
              },
              {
                path: 'docentes/:id/editar',
                lazy: lazyPage(() => import('./pages/DocenteForm')),
              },
              {
                path: 'categorias/:id',
                lazy: lazyPage(() => import('./pages/CategoriaDetail')),
              },
              {
                path: 'ligas',
                lazy: lazyPage(() => import('./pages/Ligas')),
              },
              {
                path: 'ligas/:id',
                lazy: lazyPage(() => import('./pages/LigaDetail')),
              },
              {
                path: 'reportes',
                lazy: lazyPage(() => import('./pages/ReportesPadron')),
              },
            ],
          },
          {
            path: 'finanzas',
            children: [
              {
                index: true,
                element: <Navigate to="cuotas" replace />,
              },
              {
                path: 'cuotas',
                lazy: lazyPage(() => import('./pages/Cuotas')),
              },
              {
                path: 'comprobantes-whatsapp',
                lazy: lazyPage(() => import('./pages/WhatsAppReceiptsPage')),
              },
            ],
          },
          {
            path: 'resumen-financiero',
            lazy: lazyPage(() => import('./pages/ResumenFinanciero')),
          },
          {
            path: 'morosidad',
            lazy: lazyPage(() => import('./pages/Morosidad')),
          },
          {
            path: 'becados',
            lazy: lazyPage(() => import('./pages/Becados')),
          },
          {
            path: 'caja',
            lazy: lazyPage(() => import('./pages/Caja')),
          },
          {
            path: 'documental',
            lazy: lazyPage(() => import('./pages/DocumentacionDashboard')),
          },
          {
            path: 'comunicaciones/email',
            lazy: lazyPage(() => import('./pages/HistorialComunicaciones')),
          },
          {
            path: 'comunicaciones/nuevo-envio',
            lazy: lazyPage(() => import('./pages/NuevoEnvio')),
          },
          {
            path: 'comunicaciones/email/nuevo',
            element: <Navigate to={NEW_NOTICE_PATH} replace />,
          },
          {
            path: 'comunicaciones/email/:id',
            lazy: lazyPage(() => import('./pages/NotificacionDetail')),
          },
          {
            path: 'comunicaciones/whatsapp',
            lazy: lazyPage(() => import('./pages/WhatsAppPage')),
          },
          {
            path: 'comunicaciones',
            element: <Navigate to={EMAIL_PATH} replace />,
          },
          {
            path: 'comunicaciones/historial',
            element: <Navigate to={EMAIL_PATH} replace />,
          },
          {
            path: 'comunicaciones/nuevo',
            element: <Navigate to={NEW_NOTICE_PATH} replace />,
          },
          {
            path: 'comunicaciones/:id',
            element: <LegacyNotificationRedirect />,
          },
          {
            path: 'administracion',
            element: <Navigate to="/configuracion" replace />,
          },
          {
            path: 'configuracion',
            lazy: lazyPage(() => import('./pages/Configuracion')),
          },
          {
            path: 'usuarios',
            lazy: lazyPage(() => import('./pages/Usuarios')),
          },
          {
            path: 'auditoria',
            lazy: lazyPage(() => import('./pages/Auditoria')),
          },
          {
            path: 'automatizaciones',
            lazy: lazyPage(() => import('./pages/Automatizaciones')),
          },
          {
            path: 'automatizaciones/recategorizacion',
            lazy: lazyPage(() => import('./pages/RecategorizacionRevision')),
          },
          {
            path: 'docentes',
            lazy: lazyPage(() => import('./pages/Docentes')),
          },
          {
            path: 'docentes/nuevo',
            lazy: lazyPage(() => import('./pages/DocenteForm')),
          },
          {
            path: 'docentes/:id',
            lazy: lazyPage(() => import('./pages/DocenteDetail')),
          },
          {
            path: 'docentes/:id/editar',
            lazy: lazyPage(() => import('./pages/DocenteForm')),
          },
          {
            path: 'categorias/:id',
            lazy: lazyPage(() => import('./pages/CategoriaDetail')),
          },
          {
            path: '*',
            lazy: lazyPage(() => import('./pages/NotFound')),
          },
        ],
      },
    ],

    label: 'Inicio',
    showInNavigation: false,
  },
  {
    path: '/admin',
    element: <AdminLayout />,
    hydrateFallbackElement: <FullPageLoader text="Cargando..." />,
    children: [
      {
        index: true,
        lazy: lazyPage(() => import('./pages/AdminPage')),
      },
    ],
    label: 'Admin',
    showInNavigation: true,
  },
])
