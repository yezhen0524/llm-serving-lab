FROM eclipse-temurin:21-jdk AS build
WORKDIR /app
COPY Gateway.java .
RUN javac --release 21 Gateway.java
FROM eclipse-temurin:21-jre
WORKDIR /app
COPY --from=build /app/Gateway.class .
# Loopback-only by design; for Linux local use host networking with explicit args.
ENTRYPOINT ["java","-cp","/app","Gateway"]
