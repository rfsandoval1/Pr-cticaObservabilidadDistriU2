# Demo de observabilidad con Jaeger

Demo de trazas distribuidas entre dos servicios Python: `servicio-pedidos`
consulta a `servicio-inventario`. OpenTelemetry exporta las trazas a Jaeger
usando OTLP.

## Requisitos

- Docker y Docker Compose

## Iniciar

Desde la raíz del repositorio, ejecuta:

```powershell
docker compose -f .\PrácticaObservabilidad\observabilidad-jaeger-demo\docker-compose.yml up --build
```

También puedes entrar al directorio `PrácticaObservabilidad\observabilidad-jaeger-demo` y ejecutar:

```sh
docker compose up --build
```

Prueba la comunicacion entre servicios (crea un pedido y reserva inventario):

```sh
curl -X POST "http://localhost:8000/pedidos?item=teclado-mecanico&cantidad=1&escenario=normal"
```

La respuesta incluye la confirmacion y los datos de la reserva del servicio de
inventario. Tambien puedes probar los servicios directamente:

```sh
curl http://localhost:8000/health
curl http://localhost:8001/health
```

Abre [http://localhost:16686](http://localhost:16686), selecciona
`servicio-pedidos` en el buscador y pulsa **Find Traces** para ver la traza
que cruza ambos servicios.

## Ver logs

Desde este directorio, ejecuta:

```sh
docker compose logs -f servicio-pedidos servicio-inventario
```

Si estás en la raíz del repositorio, indica la ruta al archivo Compose:

```powershell
docker compose -f .\PrácticaObservabilidad\observabilidad-jaeger-demo\docker-compose.yml logs -f servicio-pedidos servicio-inventario
```

Pulsa `Ctrl+C` para dejar de seguir los logs; esto no detiene los contenedores.

Para detener los contenedores:

```sh
docker compose down
```
