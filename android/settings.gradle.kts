pluginManagement {
    repositories { gradlePluginPortal(); google(); mavenCentral() }
}
dependencyResolutionManagement {
    repositories { google(); mavenCentral() }
}
rootProject.name = "LazyWarpCam"
include(":protocol")
// The Android app module needs the Android SDK (Android Studio); the protocol module builds anywhere.
val sdk = System.getenv("ANDROID_HOME") ?: java.util.Properties().let { p ->
    file("local.properties").takeIf { it.exists() }?.inputStream()?.use { p.load(it) }; p.getProperty("sdk.dir")
}
if (sdk != null) include(":app")
