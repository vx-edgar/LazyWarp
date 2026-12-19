plugins {
    id("com.android.application") version "8.7.3"
    kotlin("android") version "2.0.21"
}
android {
    namespace = "app.lazywarp.cam"
    compileSdk = 35
    defaultConfig { applicationId = "app.lazywarp.cam"; minSdk = 29; targetSdk = 35; versionCode = 1; versionName = "0.1" }
    sourceSets["main"].kotlin.srcDir("../protocol/src/main/kotlin")
}
dependencies {
    implementation("androidx.activity:activity-ktx:1.9.3")
    implementation("com.squareup.okhttp3:okhttp:4.12.0")
    implementation("com.journeyapps:zxing-android-embedded:4.3.0")
}
